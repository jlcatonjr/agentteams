"""#473 and its siblings: every slug check refuses a trailing newline.

``re.match`` with a pattern ending in ``$`` accepts ``"agent\\n"``, because ``$`` also matches just before a final
newline. Each check below now uses ``fullmatch``.
"""
from __future__ import annotations

import pytest

from agentteams import sandbox_handoff, sandbox_tokens, slugs
from agentteams.cli import adopt_merge_gate as amg


@pytest.mark.parametrize("slug", ["agent\n", "agent\r\n", "\nagent"])
def test_adopt_merge_gate_refuses(slug):
    with pytest.raises(amg.AdoptMergeError):
        amg._check_slugs([slug])


def test_sandbox_tokens_refuses():
    with pytest.raises(ValueError):
        sandbox_tokens.checked_slug("agent\n", "agent")
    assert sandbox_tokens.checked_slug("agent-1", "agent") == "agent-1"


@pytest.mark.parametrize("pattern", [slugs.AGENT_SLUG_RE, slugs.SAFE_NAME_RE, sandbox_tokens._SLUG_RE])
def test_patterns_reject_a_newline_under_fullmatch(pattern):
    assert pattern.fullmatch("agent") and not pattern.fullmatch("agent\n")


def test_shared_check_refuses_a_newline():
    check = slugs.is_agent_slug
    assert check("ok") and not check("ok\n") and not check("\nok") and not check(None)


def test_agent_slug_cap():
    assert slugs.is_agent_slug("a" * 80, max_len=80) and not slugs.is_agent_slug("a" * 81, max_len=80)
    assert not slugs.is_agent_slug("Agent")
    assert slugs.SAFE_NAME_RE.fullmatch("Agent.v1") and not slugs.SAFE_NAME_RE.fullmatch(".hidden")


def test_handoff_slug_refuses_a_newline_and_keeps_its_cap():
    def spec(slug):
        return sandbox_handoff.HandoffSpec(slug=slug, purpose="p", blocked_by="b", steps=["true"])

    for bad in ("agent\n", "a" * 81):
        with pytest.raises(sandbox_handoff.HandoffError, match="must be lowercase"):
            sandbox_handoff.validate_spec(spec(bad))


#: Every module whose slug pattern equals a shared one imports it rather than restating it.
SHARED = {"mcp_detect": "AGENT_SLUG_RE", "sandbox_state": "AGENT_SLUG_RE", "sandbox_tokens": "AGENT_SLUG_RE",
          "wasm_config": "AGENT_SLUG_RE", "cli.adopt_only": "AGENT_SLUG_RE", "cli.adopt_merge_gate": "AGENT_SLUG_RE",
          "frameworks.copilot_vscode": "AGENT_SLUG_RE", "frameworks._codex_wasm_gate": "AGENT_SLUG_RE",
          "interop_grant_check": "SAFE_NAME_RE", "canonical:_SAFE_SLUG_RE": "SAFE_NAME_RE",
          "interop_helpers:_SAFE_SLUG_RE": "SAFE_NAME_RE"}


@pytest.mark.parametrize("where", sorted(SHARED))
def test_modules_share_the_slug_pattern(where):
    import importlib

    mod, _, name = where.partition(":")
    try:
        module = importlib.import_module(f"agentteams.{mod}")
    except ImportError as exc:       # canonical needs jsonschema
        pytest.skip(str(exc))
    assert getattr(module, name or "_SLUG_RE") is getattr(slugs, SHARED[where])


def test_no_slug_check_uses_match_any_more():
    from pathlib import Path

    import re

    root = Path(__file__).resolve().parent.parent / "agentteams"
    call = re.compile(r"\b_\w*SLUG\w*_RE\.match\(")          # _SLUG_RE, _SAFE_SLUG_RE, _SLUG_VALUE_RE, ...
    # Negative control: the guard sees a .match( call and passes a .fullmatch( one.
    assert call.search("ok = _SAFE_SLUG_RE.match(s)") and not call.search("ok = _SAFE_SLUG_RE.fullmatch(s)")
    offenders = [str(p.relative_to(root)) for p in root.rglob("*.py") if call.search(p.read_text("utf-8"))]
    assert not offenders, offenders


def test_update_lock_slug_values_refuse_a_newline():
    from agentteams import update_lock

    assert update_lock._SLUG_VALUE_RE.fullmatch("claude,goose") and not update_lock._SLUG_VALUE_RE.fullmatch("x\n")
