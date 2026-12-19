"""Tests for Stage 3 context-anchored targeted wakeup and 3-stage stale-work triage."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from agentteams import _coord_bus, _coord_stale_digest, _coord_stale_watchdog, _coord_threads


def test_find_antigravity_transcript_valid_and_rejects_traversal(tmp_path: Path) -> None:
    brain = tmp_path / "brain"
    conv_id = "80b711e0-be1a-479f-a613-db832d1d5747"
    log = brain / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text('{"step": 1}\n', encoding="utf-8")

    found = _coord_stale_watchdog.find_antigravity_transcript(conv_id, brain_dir=brain)
    assert found.endswith("transcript.jsonl")
    assert _coord_stale_watchdog.find_antigravity_transcript("../escape", brain_dir=brain) == ""
    assert _coord_stale_watchdog.find_antigravity_transcript("missing-conv", brain_dir=brain) == ""


def test_build_context_anchored_stale_prompt_includes_durable_anchors() -> None:
    prompt = _coord_stale_watchdog.build_context_anchored_stale_prompt(
        "agentteams",
        item={
            "kind": "conflicting_pr",
            "severity": "high",
            "workspace_rel": "~/githubrepositories/agentteams",
            "branch": "feat/coord-bus-remediation",
            "pr_number": 787,
            "pr_url": "https://github.com/jlcatonjr/agentteams/pull/787",
            "thread_key": "2026-W51-thread",
            "transcript_path": "~/.gemini/antigravity/brain/conv-1/.system_generated/logs/transcript.jsonl",
        },
        stale_hours=3.0,
    )
    assert "feat/coord-bus-remediation" in prompt
    assert "#787" in prompt
    assert "transcript.jsonl" in prompt
    assert "Investigate to update your understanding of the current context" in prompt


def test_run_three_stage_auto_retires_zombie_thread_and_only_wakes_genuine_stall(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    ws_clean = tmp_path / "cleanrepo"
    ws_stalled = tmp_path / "stalledrepo"
    ws_clean.mkdir()
    ws_stalled.mkdir()

    # Team 1: zombie thread (old, NO pending bus messages) -> must be auto-retired, NOT woken
    base_ts = 1_800_000_000.0
    _coord_threads.register_thread_session(
        bus, team="cleanteam", thread_key="old-finished-thread", conversation_id="conv-old", now=base_ts
    )

    # Team 2: genuinely stalled aging bus message (>3h old)
    enq = _coord_bus.enqueue_message(
        bus,
        sender="agentteams",
        recipient="stalledteam",
        subject="Important pending task",
        body="Secret body must not appear in C-4 prompt",
        priority="high",
        correlation_id="real-stall-thread",
    )
    msg_path = Path(enq)
    env_data = json.loads(msg_path.read_text(encoding="utf-8"))
    env_data["ts"] = "2026-01-01T00:00:00Z"
    msg_path.write_text(json.dumps(env_data), encoding="utf-8")
    os.utime(msg_path, (base_ts, base_ts))

    # Register an Antigravity session for stalledteam so Stage 3 wakes via ConversationService
    stalled_team_dir = bus / "stalledteam"
    stalled_team_dir.mkdir(parents=True, exist_ok=True)
    (stalled_team_dir / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:4242", "project_id": "proj-stalled"}),
        encoding="utf-8",
    )

    posted: list[tuple[str, dict[str, Any]]] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        posted.append((url, payload))
        return 200, {"conversation": {"id": "conv-woken-1"}}

    run_ts = base_ts + 20_000.0
    out = _coord_stale_watchdog.run_three_stage_stale_triage(
        bus,
        {"cleanteam": ws_clean, "stalledteam": ws_stalled},
        stale_after_seconds=10800.0,
        auto_retire=True,
        dry_run=False,
        http_post=fake_post,
        now=run_ts,
    )

    digest = out["digest"]
    assert digest["retired_count"] == 1
    assert digest["retired_threads"][0]["thread_key"] == "old-finished-thread"
    # Verify zombie thread is actually retired in active-threads.json
    assert _coord_threads._read_registry(bus, "cleanteam")["old-finished-thread"]["status"].startswith("retired")
    # Verify digest file written and readable by Stage 2
    saved = _coord_stale_digest.read_stale_digest(bus)
    assert saved["retired_count"] == 1
    assert saved["stalled_count"] >= 1
    # Verify ONLY stalledteam was woken (never cleanteam) and C-4 body was not inlined
    create_calls = [payload for url, payload in posted if url.endswith("/CreateConversation")]
    assert len(create_calls) == 1
    prompt_text = create_calls[0]["prompt"][0]["text"]
    assert "stalledteam" in prompt_text
    assert "Secret body must not appear" not in prompt_text

    # Second run 1 hour later: within 12h cooldown -> no duplicate wakeup
    out2 = _coord_stale_watchdog.run_three_stage_stale_triage(
        bus,
        {"cleanteam": ws_clean, "stalledteam": ws_stalled},
        stale_after_seconds=10800.0,
        auto_retire=True,
        dry_run=False,
        http_post=fake_post,
        now=run_ts + 3600.0,
    )
    assert out2["wakeups"] == []
