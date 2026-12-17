"""Phase 2 PR-4: the notify watermark, the hook guard and the macOS kqueue wake."""

from __future__ import annotations

import datetime as _dt
import json
import os
import select
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from agentteams import _coord_backend, _coord_dispatch, _coord_notify, coord
from agentteams._coord_dual import DualBackend
from agentteams.frameworks._coord_hook_emit import coord_hook_files, coord_session_hook_files, watermark_guard

SECRET = "TOP-SECRET-SUBJECT-TEXT"


def _private(path: Path) -> Path:
    missing = [p for p in (path, *path.parents) if not p.exists()]
    for p in reversed(missing):
        p.mkdir(mode=0o700)
        os.chmod(p, 0o700)
    return path


@pytest.fixture
def bus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("AGENTTEAMS_COORD_EXCLUSIVE", raising=False)
    monkeypatch.delenv("AGENTTEAMS_COORD_BACKEND", raising=False)
    return _private(tmp_path / "home" / ".agentteams") / "bus"


def _mark(bus: Path, team: str) -> dict:
    mark = _coord_notify.read_watermark(bus, team)
    assert mark is not None
    return mark


# ---------------------------------------------------------------------------
# The watermark is written after the rename / commit, counts only (C2)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("backend_name", ["maildir", "dual"])
def test_watermark_tracks_every_write_and_carries_no_subject(
    bus: Path, monkeypatch: pytest.MonkeyPatch, backend_name: str
) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", backend_name)
    beta = _coord_backend.get_backend(bus, "beta")
    alpha = _coord_backend.get_backend(bus, "alpha")
    env = beta.enqueue(recipient="alpha", subject=SECRET, body=SECRET)
    first = _mark(bus, "alpha")
    assert first["pending"] == 1 and "latest_id" not in first
    raw = _coord_notify.watermark_path(bus, "alpha").read_text(encoding="utf-8")
    assert SECRET not in raw and set(json.loads(raw)) == {"pending", "seq"} and env["id"] not in raw
    assert raw.startswith('{"pending":1,"seq":')  # the hook guard's grep/sed depend on this shape
    assert oct(_coord_notify.watermark_path(bus, "alpha").stat().st_mode & 0o777) == "0o600"

    claimed = alpha.claim(lease_seconds=60)
    assert claimed is not None
    second = _mark(bus, "alpha")
    assert second["pending"] == 0 and second["seq"] > first["seq"]

    alpha.nack(msg_id=claimed["id"], reason="later")
    assert _mark(bus, "alpha")["pending"] == 1
    claimed = alpha.claim(lease_seconds=60)
    alpha.ack(msg_id=claimed["id"], outcome="closed")
    assert _mark(bus, "alpha")["pending"] == 0
    assert _mark(bus, "beta")["pending"] == 1  # the ack reply went to the sender

    past = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    beta.enqueue(recipient="alpha", subject="ttl", body="b", expires_at=past)
    assert _mark(bus, "alpha")["pending"] == 1
    assert alpha.expire()["expired"]
    assert _mark(bus, "alpha")["pending"] == 0
    for team in ("alpha", "beta"):
        assert SECRET not in _coord_notify.watermark_path(bus, team).read_text(encoding="utf-8")


def test_watermark_is_written_after_the_maildir_rename(bus: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[int] = []
    real = _coord_notify.refresh_maildir_watermark

    def spy(bus_dir: Path, team: str) -> Path:
        seen.append(len(list((bus_dir / team / "new").glob("*.json"))))
        return real(bus_dir, team)

    monkeypatch.setattr(_coord_notify, "refresh_maildir_watermark", spy)
    _coord_backend.get_backend(bus, "beta").enqueue(recipient="alpha", subject="s", body="b")
    assert seen == [1]


def test_dual_watermark_is_written_after_the_bus_db_commit(bus: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams import _bus_db_ops

    order: list[str] = []
    real_mirror = _bus_db_ops.mirror_envelope
    real_refresh = _coord_notify.refresh_maildir_watermark

    def mirror(*a: object, **k: object) -> object:
        order.append("mirror")
        return real_mirror(*a, **k)

    def refresh(bus_dir: Path, team: str) -> Path:
        order.append("watermark")
        return real_refresh(bus_dir, team)

    monkeypatch.setattr(_bus_db_ops, "mirror_envelope", mirror)
    monkeypatch.setattr(_coord_notify, "refresh_maildir_watermark", refresh)
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "dual")
    backend = _coord_backend.get_backend(bus, "beta")
    assert isinstance(backend, DualBackend)
    backend.enqueue(recipient="alpha", subject="s", body="b")
    assert order == ["mirror", "watermark"]


def test_watermark_failure_never_fails_the_write_and_drops_the_stale_file(
    bus: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    beta = _coord_backend.get_backend(bus, "beta")
    beta.enqueue(recipient="alpha", subject="s", body="b")
    assert _coord_notify.watermark_path(bus, "alpha").is_file()

    def boom(*_a: object, **_k: object) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(_coord_notify, "refresh_maildir_watermark", boom)
    env = beta.enqueue(recipient="alpha", subject="s2", body="b")
    assert (bus / "alpha" / "new" / f"{env['id']}.json").is_file()
    assert not _coord_notify.watermark_path(bus, "alpha").exists()  # hooks now run the full check


def _victim(tmp_path: Path) -> Path:
    """A folder outside the bus holding a file named like a watermark."""
    folder = _private(tmp_path / "home" / "elsewhere")
    (folder / "alpha.json").write_text("keep me", encoding="utf-8")
    return folder


def test_a_failed_refresh_deletes_nothing_through_a_symlinked_notify_folder(bus: Path, tmp_path: Path) -> None:
    victim = _victim(tmp_path)
    bus.mkdir(mode=0o700)
    _coord_notify.notify_dir_for(bus).symlink_to(victim)
    _coord_notify._refresh_failed(_coord_notify.notify_dir_for(bus), "alpha", OSError("x"))
    assert (victim / "alpha.json").read_text(encoding="utf-8") == "keep me"


def test_a_failed_refresh_deletes_nothing_under_a_symlinked_ancestor(bus: Path, tmp_path: Path) -> None:
    victim = _victim(tmp_path)
    real = _private(tmp_path / "home" / "real")
    os.rename(victim, real / ".notify")
    link = tmp_path / "home" / "link"
    link.symlink_to(real)
    _coord_notify._refresh_failed(link / ".notify", "alpha", OSError("x"))
    assert (real / ".notify" / "alpha.json").read_text(encoding="utf-8") == "keep me"


def test_a_failed_refresh_removes_the_watermark_from_a_verified_folder(bus: Path) -> None:
    _coord_backend.get_backend(bus, "beta").enqueue(recipient="alpha", subject="s", body="b")
    mark = _coord_notify.watermark_path(bus, "alpha")
    assert mark.is_file()
    _coord_notify._refresh_failed(_coord_notify.notify_dir_for(bus), "alpha", OSError("x"))
    assert not mark.exists()


def test_read_watermark_rejects_symlinks_and_garbage(bus: Path, tmp_path: Path) -> None:
    notify = _private(_coord_notify.notify_dir_for(bus))
    target = notify / "alpha.json"
    target.write_text("not json", encoding="utf-8")
    assert _coord_notify.read_watermark(bus, "alpha") is None
    target.write_text('{"pending": -1, "seq": 1}', encoding="utf-8")
    assert _coord_notify.read_watermark(bus, "alpha") is None
    target.unlink()
    real = tmp_path / "real.json"
    real.write_text('{"pending":0,"seq":1}', encoding="utf-8")
    target.symlink_to(real)
    assert _coord_notify.read_watermark(bus, "alpha") is None


def test_notify_dir_is_hidden_from_bus_team_listings(bus: Path) -> None:
    _coord_backend.get_backend(bus, "beta").enqueue(recipient="alpha", subject="s", body="b")
    from agentteams._coord_dual import _bus_teams

    assert (bus / ".notify").is_dir() and ".notify" not in _bus_teams(bus)


# ---------------------------------------------------------------------------
# The hook guard: skip Python when nothing is pending, fail open otherwise
# ---------------------------------------------------------------------------


def _run_guard(home: Path, team: str, coord_dir: Path) -> subprocess.CompletedProcess[str]:
    script = watermark_guard(team, str(coord_dir)) + "echo FULL-CHECK"
    sh = shutil.which("sh") or "/bin/sh"
    return subprocess.run([sh, "-c", script], env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
                          capture_output=True, text=True, timeout=30, check=False)


@pytest.fixture
def hook_env(bus: Path, tmp_path: Path) -> tuple[Path, Path]:
    coord_dir = tmp_path / "ws" / "references" / "cross-orchestrator-requests"
    coord_dir.mkdir(parents=True)
    (bus / "alpha" / "new").mkdir(parents=True)
    return bus.parent.parent, coord_dir


def _full_check(bus: Path, coord_dir: Path) -> dict:
    return _coord_dispatch.hook_check(coord_dir, team="alpha", bus_dir=bus, record_seen=True)


def test_hook_guard_skips_python_when_nothing_is_pending(bus: Path, hook_env: tuple[Path, Path]) -> None:
    home, coord_dir = hook_env
    assert _run_guard(home, "alpha", coord_dir).stdout.strip() == "FULL-CHECK"  # no watermark yet
    time.sleep(0.05)
    assert _full_check(bus, coord_dir)["count"] == 0  # writes the first watermark and the stamp
    assert (bus / ".notify" / "alpha.hook-seen").is_file()
    assert _run_guard(home, "alpha", coord_dir).stdout == ""  # skipped: Python never started


def test_hook_guard_runs_the_full_check_after_an_enqueue(bus: Path, hook_env: tuple[Path, Path]) -> None:
    home, coord_dir = hook_env
    time.sleep(0.05)
    _full_check(bus, coord_dir)
    assert _run_guard(home, "alpha", coord_dir).stdout == ""
    time.sleep(0.05)
    _coord_backend.get_backend(bus, "beta").enqueue(recipient="alpha", subject="s", body="b")
    assert _run_guard(home, "alpha", coord_dir).stdout.strip() == "FULL-CHECK"


def test_hook_guard_catches_a_handoff_file_and_a_direct_maildir_write(bus: Path, hook_env: tuple[Path, Path]) -> None:
    home, coord_dir = hook_env
    time.sleep(0.05)
    _full_check(bus, coord_dir)
    assert _run_guard(home, "alpha", coord_dir).stdout == ""
    time.sleep(0.05)
    (coord_dir / "new-handoff.md").write_text("x", encoding="utf-8")
    assert _run_guard(home, "alpha", coord_dir).stdout.strip() == "FULL-CHECK"
    (coord_dir / "new-handoff.md").unlink()
    time.sleep(0.05)
    _full_check(bus, coord_dir)
    time.sleep(0.05)
    (bus / "alpha" / "new" / "bypass.json").write_text("{}", encoding="utf-8")  # a writer without the seam
    assert _run_guard(home, "alpha", coord_dir).stdout.strip() == "FULL-CHECK"


@pytest.mark.parametrize("content", ["", "garbage", '{"pending":0}', '{"seq":5,"pending":0}',
                                     '{"pending":1,"seq":5}'])
def test_hook_guard_fails_open_on_an_invalid_watermark(bus: Path, hook_env: tuple[Path, Path], content: str) -> None:
    home, coord_dir = hook_env
    time.sleep(0.05)
    _full_check(bus, coord_dir)
    (bus / ".notify" / "alpha.hook-seen").write_text("5\n", encoding="utf-8")
    os.utime(bus / ".notify" / "alpha.hook-seen", (time.time() + 60, time.time() + 60))
    (bus / ".notify" / "alpha.json").write_text(content, encoding="utf-8")
    assert _run_guard(home, "alpha", coord_dir).stdout.strip() == "FULL-CHECK"


def test_hook_guard_fails_open_when_the_watermark_is_missing(bus: Path, hook_env: tuple[Path, Path]) -> None:
    home, coord_dir = hook_env
    time.sleep(0.05)
    _full_check(bus, coord_dir)
    (bus / ".notify" / "alpha.json").unlink()
    assert _run_guard(home, "alpha", coord_dir).stdout.strip() == "FULL-CHECK"


def test_no_stamp_while_items_are_pending(bus: Path, hook_env: tuple[Path, Path]) -> None:
    _home, coord_dir = hook_env
    _coord_backend.get_backend(bus, "beta").enqueue(recipient="alpha", subject="s", body="b")
    assert _full_check(bus, coord_dir)["count"] == 1
    assert not (bus / ".notify" / "alpha.hook-seen").exists()


def test_guard_is_omitted_for_unsafe_inputs() -> None:
    assert watermark_guard("a..b", "references/x") == ""
    assert watermark_guard("Bad Team", "references/x") == ""
    assert watermark_guard("alpha", 'refs/"; rm -rf ~; "') == ""
    assert watermark_guard("alpha", "refs/$(id)") == ""
    assert watermark_guard("alpha", "${CLAUDE_PROJECT_DIR}/references/x").startswith('B="$HOME/.agentteams/bus"')


def test_every_emitted_coord_hook_carries_the_guard() -> None:
    manifest = {"team_id": "alpha"}
    commands = [json.loads(coord_hook_files(manifest)[0][1])["hooks"]["SessionStart"][0]["hooks"][0]["command"]]
    for fw in ("copilot-cli", "codex"):
        text = coord_session_hook_files(fw, manifest)[0][1]
        commands.append(text)
    from agentteams.frameworks.antigravity import _inert_hooks_example

    commands.append(_inert_hooks_example("alpha"))
    for cmd in commands:
        assert '.notify/alpha.hook-seen' in cmd and "hook-check --team alpha" in cmd


# ---------------------------------------------------------------------------
# wait_for_change: kqueue wake on macOS, poll everywhere else
# ---------------------------------------------------------------------------

needs_kqueue = pytest.mark.skipif(not hasattr(select, "kqueue"), reason="select.kqueue unavailable (Linux keeps the poll)")


def _enqueue_later(bus: Path, delay: float) -> threading.Thread:
    def run() -> None:
        time.sleep(delay)
        _coord_backend.get_backend(bus, "beta").enqueue(recipient="alpha", subject="s", body="b")

    thread = threading.Thread(target=run)
    thread.start()
    return thread


@needs_kqueue
def test_kqueue_wake_beats_the_poll(bus: Path) -> None:
    (bus / "alpha" / "new").mkdir(parents=True)
    thread = _enqueue_later(bus, 0.3)
    start = time.monotonic()
    res = coord.wait_for_change(bus_dir=bus, team="alpha", timeout_seconds=20, poll_interval=8.0)
    elapsed = time.monotonic() - start
    thread.join()
    assert res["changed"] is True
    assert elapsed < 4.0  # the poll alone would sleep 8 s first


def test_poll_fallback_without_kqueue(bus: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(select, "kqueue", raising=False)
    assert not _coord_notify.kqueue_available()
    (bus / "alpha" / "new").mkdir(parents=True)
    thread = _enqueue_later(bus, 0.2)
    res = coord.wait_for_change(bus_dir=bus, team="alpha", timeout_seconds=10, poll_interval=0.1)
    thread.join()
    assert res["changed"] is True


def test_poll_fallback_times_out_cleanly_without_kqueue(bus: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(select, "kqueue", raising=False)
    (bus / "alpha" / "new").mkdir(parents=True)
    res = coord.wait_for_change(bus_dir=bus, team="alpha", timeout_seconds=0.3, poll_interval=0.1)
    assert res == {"changed": False, "timeout": True}


def _open_fds() -> int:
    for fd_dir in ("/dev/fd", "/proc/self/fd"):
        if os.path.isdir(fd_dir):
            return len(os.listdir(fd_dir))
    pytest.skip("no fd listing on this platform")


def test_no_fd_leak_across_repeated_waits(bus: Path) -> None:
    (bus / "alpha" / "new").mkdir(parents=True)
    _coord_notify.refresh_maildir_watermark(bus, "alpha")
    before = _open_fds()
    for _ in range(25):
        res = coord.wait_for_change(bus_dir=bus, team="alpha", timeout_seconds=0.05, poll_interval=0.01)
        assert res["timeout"] is True
    with pytest.raises(RuntimeError):
        with _coord_notify.VnodeWatch([bus / "alpha" / "new"]):
            raise RuntimeError("boom")
    assert _open_fds() == before


@needs_kqueue
def test_vnode_watch_registers_and_closes(bus: Path) -> None:
    new_dir = bus / "alpha" / "new"
    new_dir.mkdir(parents=True)
    with _coord_notify.VnodeWatch([new_dir, bus / "missing"]) as watch:
        assert watch.complete is False and len(watch._fds) == 1
        (new_dir / "x.json").write_text("{}", encoding="utf-8")
        assert watch.wait(5.0) is True
    assert watch._fds == [] and watch._kq is None
