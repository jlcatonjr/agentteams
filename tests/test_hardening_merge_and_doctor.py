"""Regression tests for v1.5.6 --update --merge hardening preservation, Codex notes/paths, and --doctor."""

from __future__ import annotations

import json
from pathlib import Path

from agentteams import emit
from agentteams._hardening_merge import preserve_unfenced_hardening
from agentteams.doctor import _hardening_regressions
from agentteams.frameworks._agents_dir_rewrite import rewrite_agents_dir
from agentteams.frameworks.codex import _READING_UNDER_ROLE_GATE
from agentteams.frameworks.goose_recipe_merge import reconcile_extensions


def test_preserve_claude_settings_hardening_keeps_project_denies():
    existing = json.dumps(
        {
            "permissions": {
                "deny": ["Edit(/.agentteams/**)", "Edit(/.claude/agents/**)", "Edit(/secrets/**)"]
            },
            "sandbox": {"filesystem": {"denyWrite": [".agentteams", ".private"]}},
        },
        indent=2,
    )
    fresh = json.dumps(
        {
            "permissions": {"deny": ["Edit(/.agentteams/**)"]},
            "sandbox": {"filesystem": {"denyWrite": [".claude"]}},
        },
        indent=2,
    )
    merged, notices = preserve_unfenced_hardening("../settings.hooks.example.json", existing, fresh)
    data = json.loads(merged)
    assert "Edit(/.claude/agents/**)" in data["permissions"]["deny"]
    assert "Edit(/secrets/**)" in data["permissions"]["deny"]
    assert ".agentteams" in data["sandbox"]["filesystem"]["denyWrite"]
    assert ".private" in data["sandbox"]["filesystem"]["denyWrite"]
    assert ".claude" in data["sandbox"]["filesystem"]["denyWrite"]
    assert len(notices) == 1
    assert "preserved 4 on-disk hardening entry(ies)" in notices[0]


def test_preserve_goose_sandbox_hardening_keeps_missing_subpaths():
    existing = (
        "(version 1)\n"
        "(deny file-write*\n"
        '  (subpath (string-append (param "WORKSPACE_ROOT") "/.agentteams"))\n'
        '  (subpath (string-append (param "WORKSPACE_ROOT") "/.goose/recipes"))\n'
        ")\n"
    )
    fresh = "(version 1)\n(allow default)\n"
    merged, notices = preserve_unfenced_hardening("../sandbox.sb", existing, fresh)
    assert '(subpath (string-append (param "WORKSPACE_ROOT") "/.agentteams"))' in merged
    assert '(subpath (string-append (param "WORKSPACE_ROOT") "/.goose/recipes"))' in merged
    assert len(notices) == 1
    assert "preserved 2 on-disk Seatbelt write-deny subpath(s)" in notices[0]


def test_reconcile_extensions_refuses_silent_widening_to_unscoped():
    scoped = (
        'version: "1.0.0"\n'
        'title: "Team Builder"\n'
        'description: "Builder"\n'
        'prompt: "Build team"\n'
        "extensions:\n"
        "  - type: builtin\n"
        "    name: developer\n"
        "    available_tools: [write, edit, shell, tree]\n"
        "instructions: |\n"
        "  <!-- AGENTTEAMS:BEGIN content v=1 -->\n"
        "  body\n"
        "  <!-- AGENTTEAMS:END content -->\n"
    )
    unscoped = (
        'version: "1.0.0"\n'
        'title: "Team Builder"\n'
        'description: "Builder"\n'
        'prompt: "Build team"\n'
        "extensions:\n"
        "  - type: builtin\n"
        "    name: developer\n"
        "instructions: |\n"
        "  <!-- AGENTTEAMS:BEGIN content v=1 -->\n"
        "  body\n"
        "  <!-- AGENTTEAMS:END content -->\n"
    )
    out, notices = reconcile_extensions(unscoped, scoped)
    assert out == scoped
    assert any("refused to widen scoped tool grants (developer)" in n for n in notices)


def test_reconcile_extensions_refuses_dropping_agentteams_readfs(tmp_path: Path):
    readfs_recipe = (
        'version: "1.0.0"\n'
        'title: "Reader"\n'
        'description: "Reads files"\n'
        'prompt: "Inspect repo"\n'
        "extensions:\n"
        "  - type: stdio\n"
        '    name: "agentteams_readfs"\n'
        '    cmd: "python3"\n'
        "    args:\n"
        '      - "-I"\n'
        '      - "-S"\n'
        '      - "scripts/goose-readfs-mcp.py"\n'
        "    available_tools: [read_file, list_dir, find, grep, stat]\n"
        "instructions: |\n"
        "  <!-- AGENTTEAMS:BEGIN content v=1 -->\n"
        "  on-disk body\n"
        "  <!-- AGENTTEAMS:END content -->\n"
    )
    dropped_fresh = (
        'version: "1.0.0"\n'
        'title: "Reader"\n'
        'description: "Reads files"\n'
        'prompt: "Inspect repo"\n'
        "extensions:\n"
        "  - type: builtin\n"
        "    name: developer\n"
        "instructions: |\n"
        "  <!-- AGENTTEAMS:BEGIN content v=1 -->\n"
        "  fresh body\n"
        "  <!-- AGENTTEAMS:END content -->\n"
    )
    out, notices = reconcile_extensions(dropped_fresh, readfs_recipe)
    assert out == readfs_recipe
    assert any("refused to drop agentteams_readfs" in n for n in notices)

    # Also verify --update --merge (emit_all(..., merge=True)) preserves agentteams_readfs and emits notice.
    recipes = tmp_path / ".goose" / "recipes"
    recipes.mkdir(parents=True)
    target = recipes / "reader.yaml"
    target.write_text(readfs_recipe, encoding="utf-8")
    res = emit.emit_all([("reader.yaml", dropped_fresh)], output_dir=recipes, merge=True, yes=True)
    merged_text = target.read_text(encoding="utf-8")
    assert 'name: "agentteams_readfs"' in merged_text
    assert "available_tools: [read_file, list_dir, find, grep, stat]" in merged_text
    assert any("refused to drop agentteams_readfs" in n for n in res.notices)


def test_reconcile_extensions_refuses_both_widening_and_readfs_drop():
    on_disk = (
        'version: "1.0.0"\n'
        'title: "Team Builder"\n'
        'description: "Builder"\n'
        'prompt: "Build team"\n'
        "extensions:\n"
        "  - type: builtin\n"
        "    name: developer\n"
        "    available_tools: [write, edit, shell, tree]\n"
        "  - type: stdio\n"
        '    name: "agentteams_readfs"\n'
        '    cmd: "python3"\n'
        '    args: ["-I", "-S", "scripts/goose-readfs-mcp.py"]\n'
        "    available_tools: [read_file, list_dir, find, grep, stat]\n"
        "instructions: |\n"
        "  <!-- AGENTTEAMS:BEGIN content v=1 -->\n"
        "  body\n"
        "  <!-- AGENTTEAMS:END content -->\n"
    )
    unscoped_without_readfs = (
        'version: "1.0.0"\n'
        'title: "Team Builder"\n'
        'description: "Builder"\n'
        'prompt: "Build team"\n'
        "extensions:\n"
        "  - type: builtin\n"
        "    name: developer\n"
        "instructions: |\n"
        "  <!-- AGENTTEAMS:BEGIN content v=1 -->\n"
        "  body\n"
        "  <!-- AGENTTEAMS:END content -->\n"
    )
    out, notices = reconcile_extensions(unscoped_without_readfs, on_disk)
    assert out == on_disk
    assert any("refused to widen scoped tool grants (developer)" in n for n in notices)
    assert any("refused to drop agentteams_readfs" in n for n in notices)


def test_codex_role_gate_keeps_sandbox_mode_warning():
    joined = "\n".join(_READING_UNDER_ROLE_GATE)
    assert "Codex does not enforce this agent's `sandbox_mode`" in joined


def test_rewrite_agents_dir_preserves_standalone_copilot_agent_glob():
    line = "Never edit `.github/agents/*.agent.md` without @security clearance.\n"
    assert rewrite_agents_dir(line, ".codex/agents") == line


def test_doctor_hardening_regressions_flags_missing_denies_and_widened_builder(tmp_path: Path):
    brief = {
        "write_policy": "orchestrator-only",
        "goose_tool_scoping": "grant",
    }
    (tmp_path / ".goose" / "recipes").mkdir(parents=True)
    (tmp_path / ".claude").mkdir(parents=True)
    (tmp_path / ".goose" / "sandbox.sb").write_text("(version 1)\n", encoding="utf-8")
    (tmp_path / ".claude" / "settings.hooks.example.json").write_text(
        json.dumps({"permissions": {"deny": []}, "sandbox": {"filesystem": {"denyWrite": []}}}),
        encoding="utf-8",
    )
    (tmp_path / ".goose" / "recipes" / "team-builder.yaml").write_text(
        "version: 1.0.0\ntitle: Team Builder\ndescription: x\nextensions:\n  - type: builtin\n    name: developer\ninstructions: |\n  hi\n",
        encoding="utf-8",
    )

    lines, fails = _hardening_regressions(tmp_path, brief)
    assert fails == 0
    joined = "\n".join(lines)
    assert ".goose/sandbox.sb is missing control-plane write-deny subpath(s)" in joined
    assert ".claude/settings.hooks.example.json is missing control-plane hardening" in joined
    assert ".goose/recipes/team-builder.yaml has widened tool grants" in joined


def test_preserve_claude_settings_hardening_handles_malformed_and_non_dict():
    fresh = json.dumps(
        {
            "permissions": {"deny": ["Edit(/.agentteams/**)"]},
            "sandbox": {"filesystem": {"denyWrite": [".agentteams"]}},
        },
        indent=2,
    )
    out_bad_json, notices_bad_json = preserve_unfenced_hardening("../settings.hooks.example.json", "{bad", fresh)
    assert out_bad_json == fresh
    assert len(notices_bad_json) == 1 and "invalid JSON" in notices_bad_json[0]

    out_list, notices_list = preserve_unfenced_hardening("../settings.hooks.example.json", "[]", fresh)
    assert out_list == fresh
    assert len(notices_list) == 1 and "not a JSON object" in notices_list[0]

    nondict = json.dumps({"permissions": [], "sandbox": "off"})
    out_nondict, notices_nondict = preserve_unfenced_hardening("../settings.hooks.example.json", nondict, fresh)
    assert out_nondict == fresh
    assert notices_nondict == []

    partial = json.dumps({"permissions": {"deny": ["Edit(/secrets/**)"]}, "sandbox": {"filesystem": "bad"}})
    out_partial, notices_partial = preserve_unfenced_hardening("../settings.hooks.example.json", partial, fresh)
    assert "Edit(/secrets/**)" in json.loads(out_partial)["permissions"]["deny"]
    assert len(notices_partial) == 1


def test_doctor_hardening_regressions_warns_on_malformed_and_nondict_claude_settings(tmp_path: Path):
    brief = {"control_plane_protect": True}
    (tmp_path / ".claude").mkdir(parents=True)
    claude_ex = tmp_path / ".claude" / "settings.hooks.example.json"

    claude_ex.write_text("{not-json", encoding="utf-8")
    lines, fails = _hardening_regressions(tmp_path, brief)
    assert fails == 0
    assert any("could not be parsed" in ln for ln in lines)

    claude_ex.write_text("[]", encoding="utf-8")
    lines, fails = _hardening_regressions(tmp_path, brief)
    assert fails == 0
    assert any("is not a JSON object" in ln for ln in lines)

    for payload in (
        {"permissions": [], "sandbox": "off"},
        {"permissions": {"deny": "bad"}, "sandbox": {"filesystem": []}},
        {"permissions": {"deny": []}, "sandbox": {"filesystem": {"denyWrite": "bad"}}},
    ):
        claude_ex.write_text(json.dumps(payload), encoding="utf-8")
        lines, fails = _hardening_regressions(tmp_path, brief)
        assert fails == 0
        assert any("has invalid hardening structure" in ln for ln in lines)
