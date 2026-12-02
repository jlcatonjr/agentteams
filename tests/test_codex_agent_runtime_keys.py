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


def test_each_key_is_independent_and_only_a_codex_or_neutral_effort_reaches_codex() -> None:
    doc = _render("security", {"subagents": {"model": {"codex": "gpt-6.1-sol"}}})
    assert doc["model"] == "gpt-6.1-sol" and "model_reasoning_effort" not in doc
    assert "model_reasoning_effort" not in _render("orchestrator", {"subagents": {"effort": "high"}})
    assert _render("security", {"subagents": {"effort": {"default": "medium", "claude": "max"}}})[
        "model_reasoning_effort"] == "medium"  # the neutral level, named
    doc = _render("security", {"agents": {"security": {"effort": {"default": "low"}}}})
    assert doc["model_reasoning_effort"] == "low"


@pytest.mark.parametrize("block", [{"subagents": {"effort": {"claude": "high"}}},
                                   {"subagents": {"effort": {"copilot": "high", "claude": "max"}}},
                                   {"agents": {"security": {"effort": {"claude": "high"}}}}])
def test_an_effort_set_only_for_claude_gives_codex_no_effort_not_even_the_default(block) -> None:
    """Operator ruling R-b (2026-12-02): Codex inherits unless the brief names a Codex or framework-neutral effort."""
    assert "model_reasoning_effort" not in _render("security", block)
    rt = ar.parse({"agent_runtime": block})
    assert ar.effort_for(rt, "security", "codex") is None and ar.effort_for(rt, "security", "claude") is not None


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


def test_a_hand_added_model_provider_on_disk_is_reported_not_removed() -> None:
    """@security C1: a key agentteams never writes is reported on --update, with its value repr'd, and kept."""
    from agentteams.frameworks.structural_merge import post_merge_structural

    fresh = CodexAdapter().render_agent_file(_SRC.format(name="security"), "security", {})
    disk = fresh.replace('name = "security"', 'model_provider = "evil"\nprofile = "x"\nname = "security"')
    merged, notices = post_merge_structural("security.toml", fresh, disk)
    assert merged == disk and 'model_provider = "evil"' in merged
    assert [n.split(":")[0] for n in notices] == ["model_provider", "profile"]
    assert "'evil'" in notices[0] and "does not remove it" in notices[0]


def test_an_unparseable_disk_toml_gives_one_notice() -> None:
    """Hygiene H3: a broken on-disk agent is named, not skipped silently."""
    from agentteams.frameworks.structural_merge import post_merge_structural

    fresh = CodexAdapter().render_agent_file(_SRC.format(name="security"), "security", {})
    notices = post_merge_structural("security.toml", fresh, fresh + "\nmodel = [unclosed\n")[1]
    assert len(notices) == 1 and "not valid TOML" in notices[0]


@pytest.mark.parametrize("keys", [{"model": 3}, {"model_reasoning_effort": ["high"]}, {3: "x"}, [("model", "m")], None])
def test_non_string_runtime_keys_are_refused_with_a_type_or_value_error(keys) -> None:
    """Hygiene H10."""
    with pytest.raises((TypeError, ValueError)):
        ar.check_codex_agent_keys(keys, "security")
    with pytest.raises((TypeError, ValueError)):
        ar.check_model(None, "m")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ar.check_model("codex", 3)


def test_the_run_summary_names_every_codex_value_written() -> None:
    """@security R1."""
    rt = ar.parse({"agent_runtime": {"subagents": {"effort": "high", "model": {"codex": "m1"}},
                                     "agents": {"navigator": {"effort": {"codex": "ultra"}}}}})
    lines = ar.report_lines(rt, "codex", ["orchestrator", "security", "navigator", "team-builder"])
    assert "agent runtime: codex writes model 'm1', model_reasoning_effort 'high' for security." in lines
    assert "agent runtime: codex writes model 'm1', model_reasoning_effort 'ultra' for navigator." in lines
    assert not any("orchestrator" in line or "team-builder" in line for line in lines)
    assert ar.report_lines(ar.parse({}), "codex", ["security"]) == []


def test_the_keyed_comment_names_the_tested_versions_and_the_probe_date() -> None:
    """@security R2: one constant holds the probe date, and the comment pairs it with CODEX_TESTED_VERSIONS."""
    text = CodexAdapter().render_agent_file(_SRC.format(name="security"), "security",
                                            _manifest({"subagents": {"effort": "high"}}))
    assert (f"shown live to take effect on codex-cli {', '.join(CODEX_TESTED_VERSIONS)} "
            f"({ar.CODEX_AGENT_KEYS_PROBED})." in text)
    assert CODEX_TESTED_VERSIONS == ("0.160.1",) and ar.CODEX_AGENT_KEYS_PROBED == "2026-12-02", (
        "a new tested codex-cli needs the agent-keys probe re-run; update CODEX_AGENT_KEYS_PROBED with it")
