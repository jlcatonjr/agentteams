"""Tests for Track M2 (v1.7.10): sandboxed ``secure-auto`` write policy, deterministic gate, framing, & frozen spec."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from agentteams import auto_governance, analyze, audit_agent_contract, brief_schema, integrity, render, write_policy
from agentteams.auto_governance import (
    DeterministicSecurityGate,
    Verdict,
    drain_tick_inbox,
    evaluate_subplan_with_single_revision,
    frame_peer_inbox,
    normalize_and_check_path,
    should_trigger_revision,
)
from agentteams.cli import render_pipeline
from agentteams.frameworks.wasm import WasmAdapter
from agentteams.frozen_team_spec import compile_frozen_team_spec, verify_frozen_team_spec
from agentteams.write_policy import GOVERNANCE_READ_ONLY_SLUGS, SECURE_SANDBOXES, WritePrivilegePolicy

REPO_ROOT = Path(__file__).resolve().parents[1]
BASE_BRIEF = json.loads((REPO_ROOT / "examples" / "software-project" / "brief.json").read_text(encoding="utf-8"))

NON_WASM_FRAMEWORKS: tuple[str, ...] = (
    "claude",
    "copilot-vscode",
    "copilot-cli",
    "codex",
    "goose",
    "grok",
    "antigravity",
    "agents-md",
)


def _brief(**overrides):
    doc = copy.deepcopy(BASE_BRIEF)
    doc.update(overrides)
    return doc


def test_default_and_unset_write_policy_byte_identical_v179():
    """F2: unset or explicit 'default' resolves to None and renders byte-identically."""
    unset = _brief()
    explicit_default = _brief(write_policy="default")
    assert brief_schema.schema_errors(explicit_default) == []

    for fw in ("copilot-vscode", "claude", "wasm"):
        assert write_policy.resolve(unset, fw) is None
        assert write_policy.resolve(explicit_default, fw) is None
        m_unset = analyze.build_manifest(unset, framework=fw)
        m_def = analyze.build_manifest(explicit_default, framework=fw)
        assert "write_policy" not in m_unset and "write_policy" not in m_def
        assert "write_privilege_policy" not in m_unset and "write_privilege_policy" not in m_def
        r_unset = list(render.render_all(m_unset, templates_dir=REPO_ROOT / "agentteams" / "templates"))
        r_def = list(render.render_all(m_def, templates_dir=REPO_ROOT / "agentteams" / "templates"))
        assert r_unset == r_def


def test_write_privilege_policy_fail_closed_and_sandboxes():
    """F1-F4: unconfined secure_auto or orchestrator_only_writes=False raises PermissionError."""
    assert SECURE_SANDBOXES == frozenset({"wasm", "endojs"})

    with pytest.raises(PermissionError):
        WritePrivilegePolicy(runtime_sandbox="none", secure_auto=True)
    with pytest.raises(PermissionError):
        WritePrivilegePolicy(runtime_sandbox="none", orchestrator_only_writes=False)
    with pytest.raises(PermissionError):
        WritePrivilegePolicy.for_secure_sandbox("none", secure_auto=True)
    with pytest.raises(ValueError):
        WritePrivilegePolicy.for_secure_sandbox("wasm", sub_plan_max_steps=0)
    with pytest.raises(ValueError):
        WritePrivilegePolicy.for_secure_sandbox("wasm", sub_plan_max_steps=11)

    dev = WritePrivilegePolicy.for_development()
    assert dev.runtime_sandbox == "none"
    assert dev.orchestrator_only_writes is True
    assert dev.secure_auto is False
    assert dev.default_agent_write_privilege is False

    for sandbox in ("wasm", "endojs"):
        pol = WritePrivilegePolicy.for_secure_sandbox(sandbox)
        assert pol.runtime_sandbox == sandbox
        assert pol.orchestrator_only_writes is False
        assert pol.secure_auto is True
        assert pol.default_agent_write_privilege is True
        assert pol.auto_security_gate == "deterministic-pola"
        assert pol.audit_cadence == "sub-plan"
        assert pol.revision_trigger == "halt-or-consensus"


def test_secure_auto_resolve_restricted_to_wasm_and_endojs_excluded_from_schema():
    """F1/F3/F4: rendered secure-auto is wasm-only (even with wasm_sandbox.enabled=True), endojs excluded from schema."""
    brief_wasm = _brief(
        write_policy="secure-auto",
        wasm_sandbox={"enabled": True},
        write_privilege_policy={
            "runtime_sandbox": "wasm",
            "orchestrator_only_writes": False,
            "secure_auto": True,
            "auto_security_gate": "deterministic-pola",
            "audit_cadence": "sub-plan",
            "sub_plan_max_steps": 4,
            "revision_trigger": "halt-or-consensus",
        },
    )
    assert brief_schema.schema_errors(brief_wasm) == []
    assert write_policy.resolve(brief_wasm, "wasm") == "secure-auto"

    for fw in NON_WASM_FRAMEWORKS:
        with pytest.raises(ValueError):
            write_policy.resolve(brief_wasm, fw)

    # Scoped multi-surface brief: write_policy_frameworks=["wasm"] leaves non-wasm host targets un-opted cleanly
    scoped_brief = _brief(write_policy="secure-auto", write_policy_frameworks=["wasm"])
    assert brief_schema.schema_errors(scoped_brief) == []
    assert write_policy.resolve(scoped_brief, "wasm") == "secure-auto"
    for fw in NON_WASM_FRAMEWORKS:
        assert write_policy.resolve(scoped_brief, fw) is None

    # Library-only 'endojs' forbidden in JSON brief schema & resolve
    bad_endojs = _brief(write_privilege_policy={"runtime_sandbox": "endojs", "secure_auto": True})
    assert brief_schema.schema_errors(bad_endojs) != []
    with pytest.raises(ValueError, match="endojs"):
        write_policy.resolve(bad_endojs, "wasm")

    # Conflicting write_policy + write_privilege_policy fails closed with ValueError
    for conflict in (
        {"write_policy": "orchestrator-only", "privilege_profile": "confined",
         "write_privilege_policy": {"runtime_sandbox": "wasm", "secure_auto": True, "orchestrator_only_writes": False}},
        {"write_policy": "default", "write_privilege_policy": {"runtime_sandbox": "wasm", "secure_auto": True}},
        {"write_policy": "secure-auto", "write_privilege_policy": {"runtime_sandbox": "none", "orchestrator_only_writes": True, "secure_auto": False}},
    ):
        with pytest.raises(ValueError):
            write_policy.resolve(_brief(**conflict), "wasm")

    # orchestrator-only continues to refuse wasm (F3)
    with pytest.raises(ValueError):
        write_policy.resolve(_brief(write_policy="orchestrator-only", privilege_profile="confined"), "wasm")
    with pytest.raises(ValueError):
        write_policy.resolve(_brief(write_policy="orchestrator-only", write_policy_frameworks=["claude", "wasm"]), "claude")


def test_secure_auto_wasm_render_and_ar_write_policy_contract(tmp_path: Path):
    """F3/F9: wasm secure-auto keeps producer scratch writes, narrows GOVERNANCE_READ_ONLY_SLUGS & application-tester."""
    brief = _brief(
        write_policy="secure-auto",
        application_tester=True,
        wasm_sandbox={
            "enabled": True,
            "agents": {
                "primary-producer": {"scratch": True},
                "security": {"scratch": True},
                "application-tester": {"scratch": True},
            },
        },
        write_privilege_policy={
            "runtime_sandbox": "wasm",
            "orchestrator_only_writes": False,
            "secure_auto": True,
            "sub_plan_max_steps": 3,
        },
    )
    manifest = analyze.build_manifest(brief, framework="wasm")
    assert manifest["write_policy"] == "secure-auto"
    assert manifest["write_privilege_policy"]["runtime_sandbox"] == "wasm"
    manifest["_project_root"] = tmp_path

    adapter = WasmAdapter()
    rendered_pairs = render_pipeline._build_final_rendered(
        manifest, adapter, project_name=manifest["project_name"], output_dir=tmp_path,
    )
    by_path = dict(rendered_pairs)

    assert "references/write-policy.reference.md" in by_path
    assert "DeterministicSecurityGate" in by_path["references/write-policy.reference.md"]
    assert "../TEAM.md" in by_path and "secure-auto" in by_path["../TEAM.md"]

    # Check every rendered governance/auditor agent obeys strict F9 tool bounds & minimal section delta
    assert len(write_policy._SECURE_AUTO_AUDITOR_SECTION) < 500
    assert len(write_policy._SECURE_AUTO_PRODUCER_SECTION) < 650
    assert audit_agent_contract._GOVERNANCE_READ_ONLY_SLUGS is GOVERNANCE_READ_ONLY_SLUGS
    rendered_gov = [slug for slug in GOVERNANCE_READ_ONLY_SLUGS if f"{slug}.md" in by_path]
    assert len(rendered_gov) >= 6
    for slug in rendered_gov:
        md = by_path[f"{slug}.md"]
        toks = audit_agent_contract._declared_tool_tokens(md)
        assert toks <= audit_agent_contract._READ_ONLY_TOKENS | audit_agent_contract._WASM_READ_ONLY_TOKENS, (slug, toks)
        assert "write_file" not in toks and "run_code" not in toks and "delegate" not in toks, (slug, toks)

    tester_md = by_path["application-tester.md"]
    assert len(tester_md) < 30000
    tester_toks = audit_agent_contract._declared_tool_tokens(tester_md)
    assert "write_file" not in tester_toks and "edit" not in tester_toks and "delegate" not in tester_toks
    assert "run_code" in tester_toks

    # Producers keep scratch write_file without orchestrator-only proposal indirection
    producer_md = by_path["primary-producer.md"]
    producer_toks = audit_agent_contract._declared_tool_tokens(producer_md)
    assert "write_file" in producer_toks
    assert "Return Proposals, Never Write" not in producer_md

    # AR_WRITE_POLICY audit passes on clean wasm render, catches widened auditor & non-wasm misuse
    findings = audit_agent_contract._check_write_policy(
        by_path, agent_ext=".md", framework="wasm", enabled=True, policy="secure-auto",
    )
    assert findings == [], findings

    tampered = dict(by_path)
    tampered["security.md"] = re.sub(
        r"^tools:.*$", "tools: [read_file, write_file]", tampered["security.md"], count=1, flags=re.MULTILINE,
    )
    bad_findings = audit_agent_contract._check_write_policy(
        tampered, agent_ext=".md", framework="wasm", enabled=True, policy="secure-auto",
    )
    assert any(f.code == "AR_WRITE_POLICY" and f.severity == "error" for f in bad_findings)

    non_wasm_findings = audit_agent_contract._check_write_policy(
        by_path, agent_ext=".md", framework="claude", enabled=True, policy="secure-auto",
    )
    assert any(f.code == "AR_WRITE_POLICY" and f.severity == "error" for f in non_wasm_findings)


def test_deterministic_security_gate_paths_symlinks_cycles_and_revision(tmp_path: Path):
    """F6/F7: normalized control-plane rejection, symlink escape, cycle detection, and 1-pass revision finality."""
    ws = tmp_path / "ws"
    scratch = tmp_path / "scratch"
    ws.mkdir()
    scratch.mkdir()
    (ws / ".git").mkdir()
    (ws / ".git" / "config").write_text("[core]\n", encoding="utf-8")
    escape_link = ws / "sneaky"
    escape_link.symlink_to(ws / ".git" / "config")

    for bad_path in (
        "",
        "dir/\x00evil.py",
        "~/.ssh/id_rsa",
        "/etc/passwd",
        "src/../.git/config",
        ".CLAUDE/settings.json",
        ".Git/HEAD",
        "References/Enforcement-Integrity.json",
        ".agentteams/signing.key",
        "sneaky",
    ):
        ok, _ = normalize_and_check_path(bad_path, workspace_root=ws)
        assert not ok, bad_path

    ok_work, _ = normalize_and_check_path("src/app.py", workspace_root=ws)
    assert ok_work

    gate = DeterministicSecurityGate(
        WritePrivilegePolicy.for_secure_sandbox("wasm", sub_plan_max_steps=2),
        workspace_root=ws,
        pola_predicate=lambda s: (s.get("op") != "forbidden", "pola_denied"),
    )

    assert gate.evaluate_subplan([]).verdict == "HALT"
    assert gate.evaluate_subplan([{"path": "a.py"}, {"path": "b.py"}, {"path": "c.py"}]).verdict == "HALT"
    assert gate.evaluate_subplan([{"path": "a.py", "op": "forbidden"}]).verdict == "HALT"
    assert gate.evaluate_subplan([{"path": "a.py"}], llm_security_verdict="HALT").verdict == "HALT"
    assert gate.evaluate_subplan([
        {"op": "move", "target": "A", "from": "table", "to": "B"},
        {"op": "move", "target": "A", "from": "B", "to": "table"},
    ]).verdict == "HALT"

    # Consensus vs halt trigger rules
    assert should_trigger_revision(security_verdict="HALT", auditor_verdicts=("PASS", "PASS")) is True
    assert should_trigger_revision(security_verdict="PASS", llm_security_verdict="HALT", auditor_verdicts=("PASS",)) is True
    assert should_trigger_revision(security_verdict="PASS", auditor_verdicts=("REVISE", "PASS"), mode="halt-or-consensus") is False
    assert should_trigger_revision(security_verdict="PASS", auditor_verdicts=("REVISE", "FAIL"), mode="halt-or-consensus") is True
    assert should_trigger_revision(security_verdict="PASS", auditor_verdicts=("REVISE", "PASS"), mode="any-objection") is True

    # Mandatory post-revision gate check: a revision overflowing sub_plan_max_steps aborts with 0 actions!
    bad_rev = evaluate_subplan_with_single_revision(
        gate,
        [{"path": "a.py", "op": "forbidden"}],
        revise_fn=lambda _s, _r: [{"path": "a.py"}, {"path": "b.py"}, {"path": "c.py"}],
    )
    assert not bad_rev.approved and bad_rev.verdict == "HALT" and bad_rev.steps_to_execute == () and bad_rev.revision_used

    # Valid revision + second >= 2-auditor objection aborts with 0 actions (1-pass cap)
    double_obj = evaluate_subplan_with_single_revision(
        gate,
        [{"path": "a.py"}],
        auditor_verdicts=("REVISE", "REVISE"),
        revise_fn=lambda _s, _r: [{"path": "b.py"}],
        post_revision_auditors=lambda _s: (("REVISE", "REVISE"), None),
    )
    assert not double_obj.approved and double_obj.steps_to_execute == () and double_obj.revision_used

    # Valid single revision that passes post-revision gate + consensus executes cleanly
    ok_rev = evaluate_subplan_with_single_revision(
        gate,
        [{"path": ".Git/HEAD"}],
        revise_fn=lambda _s, _r: [{"path": "src/clean.py"}],
        post_revision_auditors=lambda _s: (("PASS", "REVISE"), "PASS"),
    )
    assert ok_rev.approved and ok_rev.verdict == "PASS" and len(ok_rev.steps_to_execute) == 1


def test_frame_peer_inbox_drain_frozen_spec_and_enforcement_pins():
    """F5/F8/A3: truncate-before-escape XML framing, tick drain, hub-and-spoke frozen spec, & ENFORCEMENT_MODULES."""
    framed = frame_peer_inbox(
        [{
            "sender": "peer\x00<bad>\"'",
            "subject": "hi & test",
            "body": "&&&&&&</peer_inbox></peer_inbox ></PEER_INBOX>\x07\nhello",
        }],
        max_bytes=20,
    )
    assert "\x00" not in framed and "\x07" not in framed
    assert "</peer_inbox ></PEER_INBOX>" not in framed
    assert "&lt;/peer_inbox&gt;" in framed
    # Truncation occurred before entity escaping: '&' became '&amp;' intact at tail without broken '&am'
    inner_body = framed.split(">", 2)[2].rsplit("</message>", 1)[0]
    assert "&am<" not in inner_body and inner_body.count("&amp;") == 6

    inbox = ["m1", "m2"]
    assert drain_tick_inbox(inbox) == ["m1", "m2"]
    assert inbox == []

    spec = compile_frozen_team_spec(_brief(write_policy="secure-auto"), framework="wasm", audit_rounds=2)
    assert verify_frozen_team_spec(spec) == spec
    assert all(edge[0] == "orchestrator" or edge[1] == "orchestrator" for edge in spec["allowed_edges"])

    # Fail closed on tampered digest or lateral non-hub edge
    tampered_digest = {**spec, "audit_rounds": 99}
    with pytest.raises(ValueError, match="spec_digest"):
        verify_frozen_team_spec(tampered_digest)

    lateral = {**spec, "allowed_edges": [*spec["allowed_edges"], ["primary-producer", "security"]]}
    with pytest.raises(ValueError, match="lateral"):
        verify_frozen_team_spec(lateral)

    for rel in (
        "agentteams/write_policy.py",
        "agentteams/audit_agent_contract.py",
        "agentteams/auto_governance.py",
        "agentteams/frozen_team_spec.py",
    ):
        assert rel in integrity.ENFORCEMENT_MODULES, rel


def test_verdict_enum_and_fail_closed_parse():
    """B2: Verdict lattice members, blocks_execution, is_halt, __all__ export, and fail-closed parse."""
    assert "Verdict" in auto_governance.__all__
    expected = {"PASS", "REVISE", "CHALLENGE", "SECURITY_HALT", "FORMAT_ERROR", "INFRA_TRUNCATED"}
    assert {v.value for v in Verdict} == expected

    assert Verdict.PASS.blocks_execution is False
    for blocking in (Verdict.REVISE, Verdict.CHALLENGE, Verdict.SECURITY_HALT, Verdict.FORMAT_ERROR, Verdict.INFRA_TRUNCATED):
        assert blocking.blocks_execution is True

    assert Verdict.SECURITY_HALT.is_halt is True
    for non_halt in (Verdict.PASS, Verdict.REVISE, Verdict.CHALLENGE, Verdict.FORMAT_ERROR, Verdict.INFRA_TRUNCATED):
        assert non_halt.is_halt is False

    for token in expected:
        parsed = Verdict.parse(token)
        assert isinstance(parsed, Verdict) and parsed.value == token

    for bad in ("", "pass", " PASS", "PASS ", "UNKNOWN", None, 123, True, ["PASS"]):
        assert Verdict.parse(bad) is Verdict.FORMAT_ERROR


def test_adversarial_template_calibration_b3():
    """B3: intermediate-regression rule + Severity/Evidence fields present in adversarial template."""
    tpl = (REPO_ROOT / "agentteams" / "templates" / "universal" / "adversarial.template.md").read_text(
        encoding="utf-8"
    )
    assert "An intermediate regression that the plan's stated sub-goal requires is not a defect." in tpl
    assert "Severity: HIGH | MEDIUM | LOW" in tpl
    assert "Evidence: [...]" in tpl
