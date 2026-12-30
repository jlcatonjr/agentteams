"""Unit tests for agentteams._coord_stale_triage (Stage 1 zero-token deterministic triage)."""

from __future__ import annotations

import datetime as _dt
import json
import os
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest

from agentteams import _coord_runtime, _coord_stale_triage, _coord_threads
from agentteams._coord_backend import MaildirBackend

_NOW = 1_800_000_000.0
_STALE_SECONDS = 10800.0


def _iso_from_epoch(ts: float) -> str:
    return _dt.datetime.fromtimestamp(ts, tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _init_git_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(repo_dir), "init", "-b", "main"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "Test User"], check=True)
    (repo_dir / "README.md").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_dir), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "commit", "-m", "init"], check=True, capture_output=True)


def _write_envelope(bus_dir: Path, team: str, bucket: str, env: dict[str, Any]) -> Path:
    bdir = MaildirBackend.bucket_dir(bus_dir, team, bucket)
    bdir.mkdir(parents=True, exist_ok=True)
    path = bdir / f"{env['id']}.json"
    path.write_text(json.dumps(env, indent=2) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# inspect_repo_git_state
# ---------------------------------------------------------------------------


def test_inspect_repo_git_state_clean_and_dirty(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)
    clean = _coord_stale_triage.inspect_repo_git_state(repo)
    assert clean == {"is_git": True, "branch": "main", "dirty_count": 0, "clean": True, "error": ""}

    (repo / "untracked.txt").write_text("x\n", encoding="utf-8")
    (repo / "README.md").write_text("changed\n", encoding="utf-8")
    dirty = _coord_stale_triage.inspect_repo_git_state(repo)
    assert dirty["is_git"] is True
    assert dirty["branch"] == "main"
    assert dirty["dirty_count"] == 2
    assert dirty["clean"] is False
    assert dirty["error"] == ""


def test_inspect_repo_git_state_rejects_non_git_missing_and_symlinks(tmp_path: Path) -> None:
    missing = _coord_stale_triage.inspect_repo_git_state(tmp_path / "nope")
    assert missing["is_git"] is False

    plain = tmp_path / "plain"
    plain.mkdir()
    assert _coord_stale_triage.inspect_repo_git_state(plain)["is_git"] is False

    real_repo = tmp_path / "real"
    _init_git_repo(real_repo)
    link_repo = tmp_path / "link-repo"
    link_repo.symlink_to(real_repo, target_is_directory=True)
    assert _coord_stale_triage.inspect_repo_git_state(link_repo)["is_git"] is False

    sym_git_dir = tmp_path / "sym-git"
    sym_git_dir.mkdir()
    (sym_git_dir / ".git").symlink_to(real_repo / ".git", target_is_directory=True)
    assert _coord_stale_triage.inspect_repo_git_state(sym_git_dir)["is_git"] is False


def test_inspect_repo_git_state_handles_subprocess_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    _init_git_repo(repo)

    def _boom(*_args: Any, **_kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd=["git"], timeout=1.0)

    monkeypatch.setattr(_coord_stale_triage.subprocess, "run", _boom)
    res = _coord_stale_triage.inspect_repo_git_state(repo, timeout=1.0)
    assert res["is_git"] is True
    assert res["dirty_count"] == 0
    assert res["error"] != ""


# ---------------------------------------------------------------------------
# inspect_open_prs
# ---------------------------------------------------------------------------


def test_inspect_open_prs_parses_and_fails_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()

    monkeypatch.setattr(_coord_stale_triage.shutil, "which", lambda _name: None)
    assert _coord_stale_triage.inspect_open_prs(repo) == []

    monkeypatch.setattr(_coord_stale_triage.shutil, "which", lambda _name: "/usr/bin/gh")
    sample = [{"number": 42, "title": "Fix", "headRefName": "feat/x", "mergeable": "CONFLICTING", "url": "https://example.invalid/pr/42"}]
    monkeypatch.setattr(
        _coord_stale_triage.subprocess,
        "run",
        lambda *_a, **_kw: subprocess.CompletedProcess(args=["gh"], returncode=0, stdout=json.dumps(sample), stderr=""),
    )
    assert _coord_stale_triage.inspect_open_prs(repo) == sample

    monkeypatch.setattr(
        _coord_stale_triage.subprocess,
        "run",
        lambda *_a, **_kw: subprocess.CompletedProcess(args=["gh"], returncode=1, stdout="", stderr="auth error"),
    )
    assert _coord_stale_triage.inspect_open_prs(repo) == []

    monkeypatch.setattr(
        _coord_stale_triage.subprocess,
        "run",
        lambda *_a, **_kw: subprocess.CompletedProcess(args=["gh"], returncode=0, stdout="{not-json", stderr=""),
    )
    assert _coord_stale_triage.inspect_open_prs(repo) == []

    link = tmp_path / "link"
    link.symlink_to(repo, target_is_directory=True)
    assert _coord_stale_triage.inspect_open_prs(link) == []


# ---------------------------------------------------------------------------
# thread_has_pending_bus_messages
# ---------------------------------------------------------------------------


def test_thread_has_pending_bus_messages_ignores_watchdog_and_done(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    _write_envelope(bus, "alpha", "new", {"id": "m-wd", "from": "coord-watchdog", "correlation_id": "t-1"})
    _write_envelope(bus, "alpha", "done", {"id": "m-done", "from": "beta", "correlation_id": "t-1"})
    assert _coord_stale_triage.thread_has_pending_bus_messages(bus, "alpha", "t-1") is False
    assert _coord_stale_triage.thread_has_pending_bus_messages(bus, "alpha", "") is False

    _write_envelope(bus, "alpha", "cur", {"id": "m-cur", "from": "beta", "handoff_id": "t-1"})
    assert _coord_stale_triage.thread_has_pending_bus_messages(bus, "alpha", "t-1") is True


# ---------------------------------------------------------------------------
# archive_antigravity_conversation
# ---------------------------------------------------------------------------


def test_archive_antigravity_conversation_dry_run_missing_ls_and_post(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus = tmp_path / "bus"
    bus.mkdir()
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)

    calls: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        calls.append((url, headers, payload))
        return 200, {"ok": True}

    dry = _coord_stale_triage.archive_antigravity_conversation(
        bus, team="alpha", conversation_id="conv-1", dry_run=True, http_post=fake_post, now=_NOW
    )
    assert dry == {"team": "alpha", "conversation_id": "conv-1", "archived": False, "dry_run": True}
    assert calls == []

    missing = _coord_stale_triage.archive_antigravity_conversation(
        bus, team="alpha", conversation_id="conv-1", dry_run=False, http_post=fake_post, now=_NOW
    )
    assert missing == {
        "team": "alpha",
        "conversation_id": "conv-1",
        "archived": False,
        "reason": "missing ANTIGRAVITY_LS_ADDRESS",
    }

    _coord_runtime.publish_agy_runtime(
        bus, ls_address="127.0.0.1:43210", csrf_token="tok-xyz", now=_NOW, probe_fn=lambda *_a: True
    )
    live = _coord_stale_triage.archive_antigravity_conversation(
        bus, team="alpha", conversation_id="conv-1", dry_run=False, http_post=fake_post, now=_NOW
    )
    assert live == {"team": "alpha", "conversation_id": "conv-1", "archived": True, "http_status": 200}
    assert len(calls) == 1
    url, headers, payload = calls[0]
    assert url == "http://127.0.0.1:43210/product.v1.ConversationService/UpdateConversation"
    assert headers["x-antigravity-csrf-token"] == "tok-xyz"
    assert payload == {"conversationId": "conv-1", "annotations": {"archived": True}}


# ---------------------------------------------------------------------------
# run_deterministic_triage
# ---------------------------------------------------------------------------


def test_run_deterministic_triage_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda *_a, **_k: True)
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda _cls: fake_home))

    bus = fake_home / ".agentteams" / "bus"
    bus.mkdir(parents=True)
    _coord_runtime.publish_agy_runtime(bus, ls_address="127.0.0.1:50051", csrf_token="csrf-1", now=_NOW)

    repo_a = fake_home / "repos" / "alpha"
    repo_b = fake_home / "repos" / "beta"
    _init_git_repo(repo_a)
    _init_git_repo(repo_b)
    (repo_b / "dirty.txt").write_text("uncommitted\n", encoding="utf-8")

    # Alpha: 1 stale thread with NO pending bus msgs (auto-retire + archive),
    #        1 stale thread WITH pending bus msg (stalled),
    #        1 fresh thread (ignored).
    _coord_threads.register_thread_session(
        bus, team="alpha", thread_key="t-idle", conversation_id="conv-idle", now=_NOW - 15000.0
    )
    _coord_threads.register_thread_session(
        bus, team="alpha", thread_key="t-busy", conversation_id="conv-busy", now=_NOW - 12000.0
    )
    _coord_threads.register_thread_session(
        bus, team="alpha", thread_key="t-fresh", conversation_id="conv-fresh", now=_NOW - 100.0
    )
    # Pending aging urgent message for t-busy + a watchdog message (ignored) + a fresh message (ignored)
    _write_envelope(bus, "alpha", "new", {
        "id": "m-urgent", "from": "beta", "to": "alpha", "priority": "urgent",
        "correlation_id": "t-busy", "to_agent": "orchestrator", "ts": _iso_from_epoch(_NOW - 20000.0),
    })
    _write_envelope(bus, "alpha", "new", {
        "id": "m-wd", "from": "coord-watchdog", "to": "alpha", "priority": "urgent",
        "correlation_id": "t-idle", "ts": _iso_from_epoch(_NOW - 20000.0),
    })
    _write_envelope(bus, "alpha", "cur", {
        "id": "m-fresh", "from": "beta", "to": "alpha", "priority": "high",
        "ts": _iso_from_epoch(_NOW - 60.0),
    })

    # Beta: conflicting open PR
    monkeypatch.setattr(
        _coord_stale_triage,
        "inspect_open_prs",
        lambda root, **_kw: (
            [
                {"number": 7, "headRefName": "feat/conflict", "mergeable": "CONFLICTING", "updatedAt": _iso_from_epoch(_NOW - 25000.0), "url": "https://example.invalid/pr/7"},
                {"number": 8, "headRefName": "feat/ok", "mergeable": "MERGEABLE", "updatedAt": _iso_from_epoch(_NOW - 25000.0), "url": "https://example.invalid/pr/8"},
            ]
            if root == repo_b
            else []
        ),
    )

    archived_posts: list[dict[str, Any]] = []

    def fake_post(_url: str, _headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        archived_posts.append(payload)
        return 200, {}

    # Dry run does not retire, does not archive, does not write digest
    dry_digest = _coord_stale_triage.run_deterministic_triage(
        bus,
        {"alpha": repo_a, "beta": repo_b},
        stale_after_seconds=_STALE_SECONDS,
        auto_retire=True,
        archive_conversations=True,
        check_prs=True,
        dry_run=True,
        write_digest=False,
        http_post=fake_post,
        now=_NOW,
    )
    assert dry_digest["retired_count"] == 1
    assert archived_posts == []
    assert not (bus / _coord_stale_triage.STALE_DIGEST_FILENAME).exists()
    assert _coord_threads._read_registry(bus, "alpha")["t-idle"]["status"] == "active"

    # Live run retires t-idle, archives conv-idle, writes 0o600 digest, sorts stalled items
    digest = _coord_stale_triage.run_deterministic_triage(
        bus,
        {"alpha": repo_a, "beta": repo_b},
        stale_after_seconds=_STALE_SECONDS,
        auto_retire=True,
        archive_conversations=True,
        check_prs=True,
        dry_run=False,
        http_post=fake_post,
        now=_NOW,
    )
    assert digest["teams_scanned"] == 2
    assert digest["retired_count"] == 1
    assert digest["retired_threads"][0]["thread_key"] == "t-idle"
    assert _coord_threads._read_registry(bus, "alpha")["t-idle"]["status"] == "retired:auto-retired-stale"
    assert _coord_threads._read_registry(bus, "alpha")["t-busy"]["status"] == "active"
    assert len(archived_posts) == 1
    assert digest["archived_conversations"][0]["archived"] is True

    # Verify sorting: high/25000 (conflicting_pr), high/20000 (aging_bus_message),
    #                 medium/12000 (active_thread_with_pending), medium/0 (dirty_worktree)
    kinds = [item["kind"] for item in digest["stalled_items"]]
    assert kinds == ["conflicting_pr", "aging_bus_message", "active_thread_with_pending", "dirty_worktree"]
    assert digest["stalled_count"] == 4
    # Home path normalization (no absolute home paths leaked)
    for item in digest["stalled_items"]:
        assert item["workspace_rel"].startswith("~/repos/")

    digest_path = bus / _coord_stale_triage.STALE_DIGEST_FILENAME
    assert digest_path.is_file()
    if os.name == "posix":
        assert stat.S_IMODE(digest_path.stat().st_mode) == 0o600
    assert json.loads(digest_path.read_text(encoding="utf-8")) == digest


def test_run_deterministic_triage_rejects_symlink_digest_target(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    bus.mkdir()
    decoy = tmp_path / "decoy.json"
    decoy.write_text("original", encoding="utf-8")
    (bus / _coord_stale_triage.STALE_DIGEST_FILENAME).symlink_to(decoy)

    with pytest.raises(OSError):
        _coord_stale_triage.run_deterministic_triage(
            bus, {}, dry_run=True, write_digest=True, now=_NOW
        )
    assert decoy.read_text(encoding="utf-8") == "original"
