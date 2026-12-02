"""bl48-55 phase 4 (#518): Codex custom agents carry `model` / `model_reasoning_effort` only when the brief sets them.

Live evidence: codex-cli 0.160.1 against a loopback fake provider (handoff results/codex-agent-keys.probe,
2026-12-02): an agent TOML's keys reached the spawned agent's request, and without them the agent inherited the
session's values. Everything else the adapter never wrote (``model_provider``, ``profile``, approval keys) stays out.
"""

from __future__ import annotations

import tomllib

import pytest

from agentteams import agent_runtime as ar
from agentteams.doctor import _runtime_table
from agentteams.frameworks._codex_role_gate_emit import CODEX_TESTED_VERSIONS
from agentteams.frameworks.codex import CodexAdapter, render_codex_agent_toml

_SRC = "---\nname: {name}\ndescription: \"d\"\ntools: ['read']\n---\n\n# {name}\n\nBody.\n"
_NEVER = {"model_provider", "model_providers", "profile", "approval_policy", "approval_mode"}


def _manifest(block: dict | None) -> dict:
    return {} if block is None else {"agent_runtime": ar.to_manifest(ar.parse({"agent_runtime": block}))}


def _render(slug: str, block: dict | None) -> dict:
    return tomllib.loads(CodexAdapter().render_agent_file(_SRC.format(name=slug), slug, _manifest(block)))


def test_codex_agent_toml_carries_model_and_effort_when_set() -> None:
    block = {"subagents": {"effort": "high", "model": {"codex": "gpt-6.1-sol"}},
             "agents": {"navigator": {"effort": {"codex": "ultra"}, "model": {"codex": "gpt-6-astra"}}}}
    doc = _render("security", block)
    assert (doc["model"], doc["model_reasoning_effort"]) == ("gpt-6.1-sol", "high")
    doc = _render("navigator", block)  # the per-agent override wins
    assert (doc["model"], doc["model_reasoning_effort"]) == ("gpt-6-astra", "ultra")
    text = CodexAdapter().render_agent_file(_SRC.format(name="security"), "security", _manifest(block))
    assert f"codex-cli {', '.join(CODEX_TESTED_VERSIONS)}" in text  # the keys name the version they were shown on


@pytest.mark.parametrize("block", [None, {}, {"subagents": {"model": {"claude": "opus", "copilot": "GPT-5"}}},
                                   {"orchestrator": {"effort": "high"}}])
def test_neither_key_is_emitted_when_nothing_sets_them(block) -> None:
    """Negative control: with nothing set for this agent on Codex, both keys are omitted, so the session's apply."""
    doc = _render("security", block)
    assert "model" not in doc and "model_reasoning_effort" not in doc
    assert ar.codex_agent_keys(_manifest(block), "security") == {}


def test_each_key_is_independent_and_the_effort_default_applies_only_once_the_brief_sets_an_effort() -> None:
    doc = _render("security", {"subagents": {"model": {"codex": "gpt-6.1-sol"}}})
    assert doc["model"] == "gpt-6.1-sol" and "model_reasoning_effort" not in doc
    doc = _render("security", {"subagents": {"effort": {"claude": "max"}}})  # the role's default (medium) covers codex
    assert doc["model_reasoning_effort"] == "medium" and "model" not in doc
    assert "model_reasoning_effort" not in _render("orchestrator", {"subagents": {"effort": "high"}})


def test_model_provider_and_other_keys_are_never_written_or_accepted() -> None:
    block = {"orchestrator": {"effort": "max", "model": {"codex": "gpt-6.1-sol"}},
             "subagents": {"effort": "high", "model": {"codex": "gpt-6.1-sol"}}}
    for slug in ("orchestrator", "security"):
        assert not set(_render(slug, block)) & _NEVER
    for key in sorted(_NEVER):
        with pytest.raises(ar.AgentRuntimeError, match="takes only model, model_reasoning_effort"):
            ar.check_codex_agent_keys({key: "x"}, "security")
        with pytest.raises(ValueError):
            render_codex_agent_toml(name="security", description="d", developer_instructions="b",
                                    sandbox_mode=None, runtime_keys={key: "x"})


@pytest.mark.parametrize("model", ["openai/gpt-5", "https://evil.example/v1", 'gpt"\nmodel_provider = "x', ""])
def test_a_model_that_could_route_elsewhere_is_refused_at_every_layer(model: str) -> None:
    with pytest.raises(ar.AgentRuntimeError):
        ar.parse({"agent_runtime": {"subagents": {"model": {"codex": model}}}})
    with pytest.raises(ValueError):
        render_codex_agent_toml(name="security", description="d", developer_instructions="b", sandbox_mode=None,
                                runtime_keys={"model": model})


@pytest.mark.parametrize("level", ["minimal", "none", "HIGH", "extreme"])
def test_an_invalid_effort_for_codex_is_refused(level: str) -> None:
    with pytest.raises(ar.AgentRuntimeError, match="codex"):
        ar.parse({"agent_runtime": {"subagents": {"effort": {"codex": level}}}})
    tampered = {"agent_runtime": {"roles": {"subagents": {"effort": {"default": "medium", "codex": level}}}}}
    with pytest.raises(ar.AgentRuntimeError):
        ar.codex_agent_keys(tampered, "security")  # from_manifest re-validates a hand-edited manifest
    with pytest.raises(ValueError):
        render_codex_agent_toml(name="security", description="d", developer_instructions="b", sandbox_mode=None,
                                runtime_keys={"model_reasoning_effort": level})


def test_the_team_builder_gets_no_keys() -> None:
    block = {"subagents": {"effort": "high", "model": {"codex": "gpt-6.1-sol"}}}
    doc = tomllib.loads(CodexAdapter().render_builder_file(_SRC.format(name="team-builder"), _manifest(block)))
    assert "model" not in doc and "model_reasoning_effort" not in doc


def test_a_keyed_agent_still_round_trips_through_cai_export() -> None:
    text = CodexAdapter().render_agent_file(_SRC.format(name="security"), "security",
                                            _manifest({"subagents": {"effort": "high"}}))
    assert CodexAdapter().parse_agent_source(text)["description"] == "d"


def test_review_critical_warnings_and_doctor_cover_codex() -> None:
    rt = ar.parse({"agent_runtime": {"agents": {"security": {"effort": {"codex": "low"},
                                                             "model": {"codex": "gpt-6-astra"}}}}})
    lines = ar.report_lines(rt, "codex", ["security", "navigator"])
    assert any("@security (review-critical governance) runs at effort low" in line for line in lines)
    assert any("@security (review-critical governance) runs on a configured model" in line for line in lines)
    table = _runtime_table(ar.parse({}), ["codex"])
    assert all("model (the session's)" in line and line.endswith("effort (the session's)") for line in table)


def test_update_merge_reports_a_changed_key_and_never_writes_it() -> None:
    from agentteams.frameworks.structural_merge import post_merge_structural

    keyed = CodexAdapter().render_agent_file(_SRC.format(name="security"), "security",
                                             _manifest({"subagents": {"effort": "high", "model": {"codex": "m1"}}}))
    bare = CodexAdapter().render_agent_file(_SRC.format(name="security"), "security", {})
    merged, notices = post_merge_structural("security.toml", keyed, bare)
    assert merged == bare  # the file's top-level keys are kept
    assert sorted(n.split(":")[0] for n in notices) == ["model", "model_reasoning_effort"]
    assert post_merge_structural("security.toml", keyed, keyed)[1] == []  # no drift, no notice
    assert post_merge_structural("security.toml", bare, keyed)[1]  # a key the brief dropped is reported too
    assert post_merge_structural("../config.toml", keyed, bare)[1] == []  # only agent files, never config.toml
