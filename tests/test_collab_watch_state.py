"""collab-watch's state directory, state file and lock (SEC-2026-11-30-collab-watch-design condition 8)."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from agentteams.collab_watch import state as cws


def test_default_state_dir_prefers_xdg_state_home() -> None:
    assert cws.default_state_dir({"XDG_STATE_HOME": "/srv/state", "HOME": "/home/example"}, "linux") == Path(
        "/srv/state/agentteams-collab-watch")


def test_default_state_dir_on_macos_is_application_support() -> None:
    assert cws.default_state_dir({"HOME": "/home/example"}, "darwin") == Path(
        "/home/example/Library/Application Support/agentteams-collab-watch")


def test_default_state_dir_ignores_a_relative_xdg_and_falls_back_on_linux() -> None:
    assert cws.default_state_dir({"XDG_STATE_HOME": "rel", "HOME": "/home/example"}, "linux") == Path(
        "/home/example/.local/state/agentteams-collab-watch")


def test_state_dir_is_created_0700(tmp_path: Path) -> None:
    d = cws.check_state_dir(tmp_path / "s")
    assert stat.S_IMODE(os.lstat(d).st_mode) == 0o700


def test_a_loose_state_dir_is_tightened_to_0700(tmp_path: Path) -> None:
    d = tmp_path / "s"
    d.mkdir(mode=0o755)
    os.chmod(d, 0o755)
    cws.check_state_dir(d)
    assert stat.S_IMODE(os.lstat(d).st_mode) == 0o700


def test_state_dir_inside_a_git_worktree_is_refused(tmp_path: Path) -> None:
    """Condition 8: the inbox holds untrusted text; it must never sit where it could be committed."""
    repo = tmp_path / "checkout"
    (repo / ".git").mkdir(parents=True)
    with pytest.raises(cws.StateDirError, match="git worktree"):
        cws.check_state_dir(repo / "tmp" / "collab-watch")
    assert not (repo / "tmp").exists()


def test_state_dir_inside_a_linked_worktree_is_refused(tmp_path: Path) -> None:
    main_git = tmp_path / "main" / ".git" / "worktrees" / "wt"
    main_git.mkdir(parents=True)
    (main_git / "HEAD").write_text("ref: refs/heads/x\n")
    wt = tmp_path / "wt"
    wt.mkdir()
    (wt / ".git").write_text(f"gitdir: {main_git}\n")
    (main_git / "gitdir").write_text(f"{wt / '.git'}\n")
    with pytest.raises(cws.StateDirError, match="git worktree"):
        cws.check_state_dir(wt / "state")


def test_state_dir_must_be_absolute_and_not_a_symlink(tmp_path: Path) -> None:
    with pytest.raises(cws.StateDirError, match="absolute"):
        cws.check_state_dir(Path("relative/state"))
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    with pytest.raises(cws.StateDirError, match="symlink"):
        cws.check_state_dir(link)


def test_state_files_are_0600_and_written_atomically(tmp_path: Path) -> None:
    d = cws.check_state_dir(tmp_path / "s")
    st = cws.State(d).load()
    st.data["cursors"]["a/b"] = "2026-11-30T12:00:00Z"
    st.save()
    path = d / cws.STATE_FILE
    assert stat.S_IMODE(os.lstat(path).st_mode) == 0o600
    assert json.loads(path.read_text())["cursors"] == {"a/b": "2026-11-30T12:00:00Z"}
    assert [p.name for p in d.iterdir()] == [cws.STATE_FILE]  # no temporary file left behind
    cws.append_private(d / "inbox.jsonl", "{}")
    assert stat.S_IMODE(os.lstat(d / "inbox.jsonl").st_mode) == 0o600


def test_a_missing_state_starts_empty(tmp_path: Path) -> None:
    st = cws.State(cws.check_state_dir(tmp_path / "s")).load()
    assert st.data["cursors"] == {} and st.data["outbox"] == [] and st.reset_reason is None


@pytest.mark.parametrize("content", ["{not json", "[]", '{"cursors": []}'])
def test_a_corrupt_state_is_moved_aside(tmp_path: Path, content: str) -> None:
    d = cws.check_state_dir(tmp_path / "s")
    (d / cws.STATE_FILE).write_text(content)
    st = cws.State(d).load("20261130T120000Z")
    assert st.data["cursors"] == {} and "corrupt" in (st.reset_reason or "")
    assert (d / "state.json.corrupt-20261130T120000Z").read_text() == content
    assert not (d / cws.STATE_FILE).exists()


def test_the_seen_set_is_bounded(tmp_path: Path) -> None:
    d = cws.check_state_dir(tmp_path / "s")
    st = cws.State(d).load()
    st.data["seen"] = {f"id{n:05d}": f"2026-11-30T12:{n // 600 % 60:02d}:00Z" for n in range(cws.MAX_SEEN + 10)}
    st.save()
    assert len(cws.State(d).load().data["seen"]) == cws.MAX_SEEN


def test_the_lock_is_exclusive(tmp_path: Path) -> None:
    d = cws.check_state_dir(tmp_path / "s")
    first, second = cws.Lock(d), cws.Lock(d)
    assert first.acquire() is True
    assert second.acquire() is False
    first.release()
    assert second.acquire() is True
    second.release()
    assert stat.S_IMODE(os.lstat(d / "lock").st_mode) == 0o600


def test_state_type_checks_its_directory() -> None:
    with pytest.raises(ValueError):
        cws.State("relative")
    with pytest.raises(ValueError):
        cws.State(42)  # type: ignore[arg-type]


def test_try_parse_iso_returns_none_for_anything_else() -> None:
    from agentteams.collab_watch.clock import iso, try_parse_iso

    assert try_parse_iso("2026-11-30T12:00:00Z") is not None
    assert iso(try_parse_iso("2026-11-30T12:00:00Z")) == "2026-11-30T12:00:00Z"
    for bad in (None, 5, "", "2026-11-30", "2026-11-30T12:00:00Z\n"):
        assert try_parse_iso(bad) is None


@pytest.mark.parametrize("content", [None, "{not json"])
def test_a_reset_state_is_marked_for_a_baseline_and_a_filing_hold(tmp_path: Path, content: str | None) -> None:
    """F7: a missing or corrupt state carries the marks that stop a replay; a sound one carries none."""
    d = cws.check_state_dir(tmp_path / "s")
    if content is not None:
        (d / cws.STATE_FILE).write_text(content)
    st = cws.State(d).load("x")
    assert st.data["rebaseline"] == {"done": {}} and st.data["filing_hold"] == cws.HOLD_PENDING
    st.data["rebaseline"]["done"]["a/b"] = "t"
    st.save()
    again = cws.State(d).load()   # a sound state is not reset again: the marks are the saved ones
    assert again.data["rebaseline"] == {"done": {"a/b": "t"}} and again.reset_reason is None


def test_an_oversized_state_is_refused_and_left_in_place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cws, "MAX_STATE_BYTES", 10)
    d = cws.check_state_dir(tmp_path / "s")
    (d / cws.STATE_FILE).write_text('{"cursors": {"a/b": "2026-11-30T12:00:00Z"}}')
    with pytest.raises(cws.StateTooLargeError, match="larger than"):
        cws.State(d).load("x")
    assert [p.name for p in d.iterdir()] == [cws.STATE_FILE]


@pytest.mark.parametrize("trace", ["inbox.jsonl", "inbox.md", "inbox.jsonl.full-20261130T120000Z",
                                   "state.json.corrupt-20261130T120000Z"])
def test_a_missing_state_beside_any_trace_of_an_earlier_one_is_a_lost_state(tmp_path: Path, trace: str) -> None:
    """F7 R2: each file only an earlier state leaves behind marks a missing state as lost, not just inbox.jsonl."""
    d = cws.check_state_dir(tmp_path / "s")
    (d / trace).write_text("x")
    st = cws.State(d).load("x")
    assert st.reset_reason and "state was lost" in st.reset_reason and trace in st.reset_reason
    assert st.data["reset_reason"] == st.reset_reason
    assert st.data["rebaseline"] == {"done": {}} and st.data["filing_hold"] == cws.HOLD_PENDING


def test_a_brand_new_state_dir_stays_quiet(tmp_path: Path) -> None:
    """Control: a fresh directory (only the lock, or files that are no trace) is not a lost state."""
    d = cws.check_state_dir(tmp_path / "s")
    cws.Lock(d).release()
    (d / "inbox.jsonl.partial").write_text("x")   # neither a rotation nor a moved-aside state
    st = cws.State(d).load("x")
    assert st.reset_reason is None and "reset_reason" not in st.data
    assert cws.lost_state_trace(d) is None
