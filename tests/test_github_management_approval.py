"""What counts as the operator's approval for actions that guard the default branch (rows 811/816; agentteams-2a).

The GitHub management section (``github_management``, on by default) names the approval; three placeholders carry it
into fenced regions of ``@pr-manager``, ``@security`` and the integration-branch reference. Pins: off renders those
regions unchanged; the wording is strict; the security rows that must not move survive; code-side guards hold.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from agentteams import github_management as gm
from agentteams.cli.management_directives import scope_is_allowed
from agentteams.render import resolve_placeholders

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "agentteams" / "templates"
OWNED = {
    "domain/pr-manager.template.md": gm.PR_CLEARANCE,
    "universal/security.template.md": gm.SECURITY_ROWS,
    "universal/integration-branch.reference.template.md": gm.RELEASE_STEP,
}
ROWS = (gm.PR_CLEARANCE, gm.SECURITY_ROWS, gm.RELEASE_STEP)


def test_on_by_default_and_off_blanks_the_rows():
    assert all(gm.placeholders({})[n] for n in ROWS)
    assert all(gm.placeholders({"github_management": False})[n] == "" for n in ROWS)


@pytest.mark.parametrize("template, name", OWNED.items())
def test_off_renders_the_template_without_the_placeholder(template, name):
    text = (TEMPLATES / template).read_text(encoding="utf-8")
    assert text.count("{" + name + "}") == 1 and re.search(r"[^\n]\{" + name + r"\}\n", text)
    off = gm.placeholders({"github_management": False})
    assert resolve_placeholders(text, {name: off[name]}) == text.replace("{" + name + "}", "")


@pytest.mark.parametrize("template, name", OWNED.items())
def test_the_placeholder_sits_inside_a_fence(template, name):
    """``--update --merge`` replaces fenced regions, so the rule reaches existing teams only from inside one."""
    before = (TEMPLATES / template).read_text(encoding="utf-8").split("{" + name + "}", 1)[0]
    assert before.rfind("AGENTTEAMS:BEGIN") > before.rfind("AGENTTEAMS:END")


def test_no_new_constraint_lines_in_git_operations():
    """The rule lives in fenced sections only (test_unfenced_constraint_ratchet measures template source)."""
    text = (TEMPLATES / "universal/git-operations.template.md").read_text(encoding="utf-8")
    assert "GITHUB_MGMT" not in text


def test_approval_wording_is_strict():
    raw = gm.placeholders({})[gm.PLACEHOLDER]
    text = " ".join(raw.split())                 # wording, not line wrapping
    for needle in ("live, in-session", "PR number and head SHA", "If the head moves, ask again",
                   "no standing or blanket approval", "signed management directive", "--match-head-commit <sha>",
                   "at least one check run has registered", "a local merge pushed there", "`--admin`", "--apply <fingerprint>",
                   "never call the branch-protection or ruleset API directly", "release-required-checks:<fingerprint>",
                   "never reaches these branches"):
        assert needle in text, needle
    assert gm.MARKER in raw


def test_pr_manager_still_never_merges():
    text = (TEMPLATES / "domain/pr-manager.template.md").read_text(encoding="utf-8")
    assert "2. **Never merge a PR.**" in text
    assert gm.placeholders({})[gm.PR_CLEARANCE].endswith("You still never merge.")


def test_security_rows_it_must_not_touch_survive_verbatim():
    """@security condition 4 (row 811): vulnscan merges stay operator-run; branch deletion keeps its Ed25519 grant."""
    text = (TEMPLATES / "universal/security.template.md").read_text(encoding="utf-8")
    assert "and never merges. Merging stays with the operator, who runs the daily run's machine-local merge digest" in text
    assert "`--branch-post-merge … --apply` (runs under an operator Ed25519 `branch-delete` grant" in text


@pytest.mark.parametrize("scope", ["merge release PR 488", "switch required-checks on main",
                                   "update branch protection", "edit ruleset"])
def test_a_management_directive_can_never_authorize_these(scope):
    assert not scope_is_allowed(scope)


def _gate_pattern() -> str:
    import ast

    tree = ast.parse((TEMPLATES / "universal/hooks/constitutional-gate.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (isinstance(node, ast.Tuple) and node.elts and isinstance(node.elts[0], ast.Constant)
                and node.elts[0].value == "branch-protection-write"):
            return node.elts[1].value
    raise AssertionError("branch-protection-write category missing")


@pytest.mark.parametrize("cmd, gated", [
    ("gh api -X PATCH repos/o/r/branches/main/protection/required_status_checks --input -", True),
    ("gh api repos/o/r/rulesets --method POST", True),
    ("gh api repos/o/r/rulesets -f name=x", True),                       # a body makes gh POST without -X
    ("curl -X PUT https://api.github.com/repos/o/r/branches/main/protection", True),
    ("gh api graphql -f query='mutation{updateBranchProtectionRule(input:{})}'", True),
    ("gh api graphql -f query='mutation{deleteRepositoryRuleset(input:{})}'", True),
    ("python3 -m agentteams.release_required_checks --pr 5 --apply 04f5a5b7daff", True),
    ("python3 -m agentteams.release_required_checks --pr 5 --ap 04f5a5b7daff", True),
    ("gh api repos/o/r/branches/main/protection/required_status_checks", False),
    ("gh api repos/o/r/branches/main/protection", False),
    ("python3 -m agentteams.release_required_checks --pr 5", False),
])
def test_the_gate_prompts_on_protection_writes(cmd, gated):
    assert bool(re.search(_gate_pattern(), cmd)) is gated


def test_the_gate_pattern_stays_fast_on_a_worst_case_line():
    """The hook caps a line at 8192 characters; this pattern must not backtrack badly on one (cf. the pr-merge 50 s)."""
    import time

    pat = re.compile(_gate_pattern())
    for line in ("gh api " + " -X" * 2730, "gh api " + "/protection" * 744, "curl " + " --request=" * 818):
        start = time.perf_counter()
        pat.search(line[:8192])
        assert time.perf_counter() - start < 0.5, line[:40]


def test_argparse_never_accepts_an_abbreviated_apply(capsys):
    from agentteams import release_required_checks as rrc

    with pytest.raises(SystemExit):
        rrc.run(["--repo", "o/r", "--pr", "5", "--appl", "abc"])


@pytest.mark.parametrize("scope", ["run release_required_checks", "required checks switch", "Branch_Protection"])
def test_the_denylist_folds_underscores_and_spaces(scope):
    assert not scope_is_allowed(scope)


def test_benign_scopes_still_pass():
    assert scope_is_allowed("draft-weekly-report")


def test_update_prints_a_notice_only_the_first_time(tmp_path):
    new = "x\n" + gm.placeholders({})[gm.PLACEHOLDER]
    (tmp_path / "CLAUDE.md").write_text("x\n", encoding="utf-8")
    assert "live approval naming the PR and head SHA" in gm.update_notice([("CLAUDE.md", new)], tmp_path)
    (tmp_path / "CLAUDE.md").write_text(new, encoding="utf-8")
    assert gm.update_notice([("CLAUDE.md", new)], tmp_path) is None
    assert gm.update_notice([("new.md", new)], tmp_path) is None


def test_the_gate_pattern_stays_fast_on_repeated_anchors():
    """@security re-verification advisory: many anchors on one line is the real worst case."""
    import time

    pat = re.compile(_gate_pattern())
    for unit in ("gh api ", "curl -X ", "gh api -f /protection "):
        line = (unit * (8192 // len(unit) + 1))[:8192]
        start = time.perf_counter()
        pat.search(line)
        assert time.perf_counter() - start < 0.5, unit


_FRAMEWORKS = ("copilot-vscode", "copilot-cli", "claude", "goose", "agents-md", "codex", "grok", "wasm")


@pytest.fixture(scope="module")
def _renders():
    import json
    import warnings

    from agentteams import analyze
    from agentteams.cli.render_pipeline import _build_final_rendered
    from agentteams.frameworks.registry import FRAMEWORKS

    brief = json.loads((ROOT / "examples" / "software-project" / "brief.json").read_text(encoding="utf-8"))
    out = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for fw in _FRAMEWORKS:
            manifest = analyze.build_manifest(json.loads(json.dumps(brief)), framework=fw)
            out[fw] = dict(_build_final_rendered(manifest, FRAMEWORKS[fw](), "x"))
    return out


@pytest.mark.parametrize("framework", _FRAMEWORKS)
def test_each_framework_ships_the_pointer_fenced_and_the_rule_beside_it(_renders, framework):
    """@security condition 1 placement ruling (2026-11-15): git-operations' pointer is inside a fence once emitted, and
    the same team's instruction file carries the fenced rule it points to."""
    from agentteams.emit import _normalize_generated_content

    out = _renders[framework]
    gitops = [k for k in out if Path(k).name.startswith("git-operations")]
    assert gitops, "no git-operations file"
    pointer = "*integration-branch merge authorization*"
    for rel in gitops:
        emitted = _normalize_generated_content(rel, out[rel])
        assert pointer in emitted
        if rel.endswith(".md"):
            before = emitted.split(pointer, 1)[0]
            assert before.rfind("AGENTTEAMS:BEGIN") > before.rfind("AGENTTEAMS:END"), rel
    rules = [v for v in out.values() if "AGENTTEAMS:BEGIN github_management_rule" in v]
    assert len(rules) == 1 and gm.MARKER in rules[0]


def test_auto_merge_on_green_ci_defaults_on_and_respects_flags():
    assert gm.auto_merge_enabled({}) is True
    assert gm.auto_merge_enabled({"auto_merge_on_green_ci": True}) is True
    assert gm.auto_merge_enabled({"auto_merge_on_green_ci": False}) is False
    assert gm.auto_merge_enabled({"github_management": False, "auto_merge_on_green_ci": True}) is False
    with pytest.raises(ValueError, match="auto_merge_on_green_ci"):
        gm.auto_merge_enabled({"auto_merge_on_green_ci": "false"})
    on_body = gm.section_body({})
    off_body = gm.section_body({"auto_merge_on_green_ci": False})
    assert "Auto-merge on green CI" in on_body
    assert "Auto-merge on green CI" not in off_body
    assert gm.MARKER in off_body


@pytest.mark.parametrize("path, protected", [
    ("src/app.py", False),
    ("docs_src/guide.md", False),
    ("tests/test_app.py", False),
    (".github/workflows/ci.yml", True),
    (".GitHub/Workflows/CI.YML", True),
    (".github/actions/setup/action.yml", True),
    ("scripts/ci-bwrap-setup.sh", True),
    ("pyproject.toml", True),
    ("Makefile", True),
    ("references/enforcement-integrity.json", True),
    ("agentteams/github_management.py", True),
    ("agentteams/branch_model.py", True),
    ("agentteams/templates/universal/hooks/constitutional-gate.py", True),
    (".claude/hooks/constitutional-gate.py", True),
    ("CLAUDE.md", True),
    ("AGENTS.md", True),
    ("sub/sitecustomize.py", True),
    ("tests/conftest.py", True),
    ("requirements-dev.txt", True),
    ("poetry.lock", True),
    ("pkg/evil.pth", True),
    ("../escape.py", True),
    ("/etc/passwd", True),
    ("C:\\Windows\\win.ini", True),
    ("", True),
    ("bad\x00name.py", True),
])
def test_is_protected_governance_path(path, protected):
    assert gm.is_protected_governance_path(path) is protected


def test_protected_governance_hits_and_extra_pinned():
    hits = gm.protected_governance_hits(
        ["src/ok.py", ".github/workflows/ci.yml", "custom/pinned.py"],
        extra_pinned=["./custom/pinned.py"],
    )
    assert hits == [".github/workflows/ci.yml", "custom/pinned.py"]
    assert gm.is_protected_governance_path(None) is True  # type: ignore[arg-type]
    assert gm.is_protected_governance_path(123) is True  # type: ignore[arg-type]
    assert gm.is_protected_governance_path("\uff0e\uff0e/escape.py") is True
    assert gm.is_protected_governance_path("bad\x7fname.py") is True
    with pytest.raises(TypeError, match="changed_paths"):
        gm.protected_governance_hits("pyproject.toml")
    with pytest.raises(TypeError, match="extra_pinned"):
        gm.is_protected_governance_path("custom/pinned.py", extra_pinned="custom/pinned.py")
    with pytest.raises(ValueError, match="auto_merge_on_green_ci"):
        gm.auto_merge_enabled({"github_management": False, "auto_merge_on_green_ci": "not-a-bool"})
