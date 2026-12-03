"""A pinned sync refuses the goose egress ``build_manifest`` refuses (finding F4, SEC-2026-11-24 C7).

``analyze.build_manifest`` refuses an ``exclusive`` goose brief whose ``goose_egress_proxy`` reaches Ollama unfiltered
(:func:`agentteams.frameworks._goose_egress.checked_goose_egress`). The pinned sync built its own privilege manifest
from the brief and re-emitted ``.goose/sandbox.sb`` with only the emitter's warning. It now applies the same check,
before anything is written.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from agentteams import multi_sync as ms

IS_MAC = sys.platform == "darwin"
_REFUSED = "localhost:11434"
_FILTER = "localhost:11500"


@pytest.fixture(autouse=True)
def _no_ollama_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OLLAMA_HOST", raising=False)


def _team(root: Path, egress: str) -> None:
    ad = root / ".claude" / "agents"
    ad.mkdir(parents=True)
    (ad / "orchestrator.md").write_text(
        "---\nname: orchestrator\ndescription: The orchestrator.\n---\n\n# Orchestrator\n\nBody.\n", encoding="utf-8")
    _set_egress(root, egress)


def _set_egress(root: Path, egress: str) -> None:
    (root / "brief.json").write_text(json.dumps({"project_name": "T", "privilege_profile": "exclusive",
                                                 "goose_egress_proxy": egress}), encoding="utf-8")


def _snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else b"")
            for p in sorted(root.rglob("*")) if not p.is_symlink()}


def test_build_manifest_and_the_sync_manifest_refuse_the_same_egress(tmp_path: Path) -> None:
    from agentteams import analyze

    with pytest.raises(ValueError, match="ollama_filter"):
        analyze.build_manifest({"project_goal": "x", "privilege_profile": "exclusive",
                                "goose_egress_proxy": _REFUSED}, framework="goose")
    priv = {"privilege_profile": "exclusive", "goose_egress_proxy": _REFUSED}
    with pytest.raises(ValueError, match="ollama_filter"):
        ms._projected_privilege_manifest(tmp_path, "goose", priv)
    with pytest.raises(ValueError, match="ollama_filter"):
        ms._emit_privilege_artifacts(tmp_path, "goose", priv, dry_run=True)


@pytest.mark.parametrize(("framework", "profile", "egress"),
                         [("goose", "exclusive", _FILTER), ("goose", "confined", _REFUSED),
                          ("claude", "exclusive", _REFUSED)])
def test_the_sync_manifest_keeps_what_build_manifest_keeps(tmp_path: Path, framework: str, profile: str,
                                                           egress: str) -> None:
    manifest = ms._projected_privilege_manifest(tmp_path, framework,
                                                {"privilege_profile": profile, "goose_egress_proxy": egress})
    assert manifest["goose_egress_proxy"] == egress


def test_sync_init_refuses_an_exclusive_egress_to_ollama_and_writes_nothing(tmp_path: Path) -> None:
    _team(tmp_path, _REFUSED)
    before = _snapshot(tmp_path)
    with pytest.raises(ValueError, match="ollama_filter"):
        ms.sync_init(tmp_path, pin="claude", frameworks=["claude", "goose"])
    assert _snapshot(tmp_path) == before
    assert not (tmp_path / ".goose").exists()


@pytest.mark.skipif(not IS_MAC, reason="goose Seatbelt emits on macOS only")
def test_run_sync_refuses_once_the_brief_points_the_egress_at_ollama(tmp_path: Path) -> None:
    """Control first: the filter's port syncs and lands in sandbox.sb; then the brief moves to Ollama's port."""
    _team(tmp_path, _FILTER)
    ms.sync_init(tmp_path, pin="claude", frameworks=["claude", "goose"])
    sb = (tmp_path / ".goose" / "sandbox.sb").read_text(encoding="utf-8")
    assert f'(allow network* (remote ip "{_FILTER}"))' in sb and "Ollama relay" not in sb
    (tmp_path / ".claude" / "agents" / "orchestrator.md").write_text(
        "---\nname: orchestrator\ndescription: Changed.\n---\n\n# Orchestrator\n\nNew body.\n", encoding="utf-8")
    _set_egress(tmp_path, _REFUSED)
    before = _snapshot(tmp_path)
    with pytest.raises(ValueError, match="ollama_filter"):
        ms.run_sync(tmp_path)
    assert _snapshot(tmp_path) == before
