"""D6b: root AGENTS.md size — a ratchet on the generator-fixed part, and the advisory generation warning.

The requested 24,000-byte budget (``ANTIGRAVITY_BUDGET_BYTES``) cannot be guaranteed: a team's brief and its
operator text add to what the generator writes. So generation only warns on the total size (it fails only when an
authorization fence ends past the budget), and this test keeps the part the generator controls from growing
unnoticed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agentteams import analyze, ingest, render
from agentteams.budget import (
    AUTHORIZATION_FENCE_IDS,
    agents_md_budget_warning,
    authorization_fence_overruns,
    warn_agents_md_budget,
)
from agentteams.frameworks._agents_md_ownership import codex_write_policy_block
from agentteams.frameworks._agents_md_slim import slim_agents_md
from agentteams.frameworks.antigravity import antigravity_runtime_block
from agentteams.frameworks.grok import grok_runtime_block
from agentteams.frameworks.registry import FRAMEWORKS
from agentteams.rules_projection import ANTIGRAVITY_BUDGET_BYTES

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "agentteams" / "templates" / "copilot-instructions.template.md"
BRIEF = ROOT / "examples" / "research-project" / "brief.json"

#: Bytes of a fully co-owned root AGENTS.md (goose render + every co-owner fence) for the reference brief,
#: recorded after the D6c shrink (was 30,911 before it; includes +174 B for the pre-trust lines that security
#: review F2 kept in grok_runtime); 28,529 until the dev-merge stub, the handle-only roster and goose dropping the
#: template comment (_agents_md_slim). Measured without a signed dev-merge file; a project that has one carries the
#: full rule. LOWER this when you shrink the generator's text.
#: Raising it needs a reason in the CHANGELOG: every byte here lands in every team's AGENTS.md.
#: Bumped 23_132 -> 23_713 (+581 B, still under 24_000 B Antigravity budget) for default-on
#: `auto_merge_on_green_ci` scoped protocol rule in `github_management_rule` (2026-12-19).
#: Bumped 23_713 -> 23_995 (+282 B, still under 24_000 B Antigravity budget) for `#602` Phase 2
#: `managed_merge_rule` Rule 11(d) third named exemption stub (2026-12-30).
GENERATOR_FIXED_BASELINE = 23_995


@pytest.fixture(scope="module")
def co_owned_agents_md() -> str:
    return slim_agents_md(_co_owned(BRIEF), Path("/nonexistent"))  # as written: no signed dev-merge file


def _co_owned(brief: Path) -> str:
    manifest = analyze.build_manifest(ingest.load(brief, scan_project=False), framework="goose")
    text = render.resolve_placeholders(TEMPLATE.read_text(encoding="utf-8"), manifest["auto_resolved_placeholders"])
    base = FRAMEWORKS["goose"]().render_instructions_file(text, manifest)
    codex = codex_write_policy_block(FRAMEWORKS["codex"]().render_instructions_file(text, manifest)) or ""
    fences = [grok_runtime_block(), antigravity_runtime_block(), codex]
    return base.rstrip("\n") + "".join(f"\n\n{f}" for f in fences if f) + "\n"


def test_generator_fixed_agents_md_does_not_grow(co_owned_agents_md: str) -> None:
    size = len(co_owned_agents_md.encode("utf-8"))
    assert size <= GENERATOR_FIXED_BASELINE, (
        f"generator-fixed root AGENTS.md is {size} B, above the recorded {GENERATOR_FIXED_BASELINE} B. Raising "
        "GENERATOR_FIXED_BASELINE needs a reason (every byte lands in every team's AGENTS.md); when you shrink "
        "the template or a co-owner fence, lower the baseline to the new size instead.")


def test_baseline_is_kept_tight(co_owned_agents_md: str) -> None:
    """A shrink lowers the baseline with it, so the ratchet never leaves slack to regrow into."""
    size = len(co_owned_agents_md.encode("utf-8"))
    assert GENERATOR_FIXED_BASELINE - size < 512, (
        f"AGENTS.md shrank to {size} B; lower GENERATOR_FIXED_BASELINE ({GENERATOR_FIXED_BASELINE}) to match.")


def test_no_warning_within_budget() -> None:
    assert agents_md_budget_warning("# x\n\n## A\n" + "a" * 100) is None


def test_warning_names_size_budget_and_largest_sections() -> None:
    text = "# T\n\n## Small\n" + "s" * 10 + "\n## Big\n" + "b" * (ANTIGRAVITY_BUDGET_BYTES + 5) + "\n"
    message = agents_md_budget_warning(text, "AGENTS.md")
    assert message is not None
    assert f"{len(text.encode())} bytes" in message and str(ANTIGRAVITY_BUDGET_BYTES) in message
    assert "Largest sections: Big " in message


def test_warning_headings_are_cleaned_and_capped() -> None:
    """F3: a heading's control characters never reach the terminal, and each is at most 60 characters."""
    text = "## Evil\x1b[2J" + "x" * 100 + "\n" + "b" * (ANTIGRAVITY_BUDGET_BYTES + 1) + "\n"
    message = agents_md_budget_warning(text)
    assert message is not None and "\x1b" not in message
    shown = message.split("Largest sections: ")[1].split(", ")[0].rsplit(" ", 2)[0]
    assert len(shown) <= 60 and shown.endswith("...") and shown.startswith("Evil[2J")


def test_emit_warns_but_still_writes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from agentteams.emit import emit_all

    out = tmp_path / ".goose" / "recipes"
    out.mkdir(parents=True)
    big = "# T\n\n## Big\n" + "b" * (ANTIGRAVITY_BUDGET_BYTES + 1) + "\n"
    result = emit_all([("../../AGENTS.md", big)], output_dir=out, yes=True)
    assert (tmp_path / "AGENTS.md").is_file() and not result.errors
    err = capsys.readouterr().err
    assert err.count("instruction budget") == 1 and "Largest sections: Big" in err


def test_dry_run_measures_the_render(tmp_path: Path) -> None:
    big = "## Big\n" + "b" * (ANTIGRAVITY_BUDGET_BYTES + 1)
    assert len(warn_agents_md_budget([("AGENTS.md", big)], tmp_path, dry_run=True)) == 1
    assert not (tmp_path / "AGENTS.md").exists()


@pytest.mark.parametrize("brief", sorted(ROOT.glob("examples/*/brief.json")), ids=lambda p: p.parent.name)
def test_governance_ends_within_antigravity_read_limit(brief: Path) -> None:
    """Antigravity reads only the first 24,000 B: the rules baseline and every authorization fence end before it."""
    doc = _co_owned(brief)
    for sid in ("constitutional_core", "constitutional_rules_baseline", *AUTHORIZATION_FENCE_IDS):
        marker = f"<!-- AGENTTEAMS:END {sid} -->"
        assert doc.count(marker) == 1, f"{brief.parent.name}: {sid} END marker missing or repeated"
        end = len(doc[: doc.index(marker) + len(marker)].encode("utf-8"))
        assert end <= ANTIGRAVITY_BUDGET_BYTES, f"{brief.parent.name}: {sid} ends at byte {end}"
    assert authorization_fence_overruns(doc) == []


def test_late_authorization_fence_fails_generation(tmp_path: Path) -> None:
    """An authorization fence past the limit is a hard error: nothing is written (the total-size check only warns)."""
    from agentteams.emit import emit_all

    out = tmp_path / ".goose" / "recipes"
    out.mkdir(parents=True)
    filler = "## Big\n" + "b" * ANTIGRAVITY_BUDGET_BYTES + "\n"
    fence = "<!-- AGENTTEAMS:BEGIN dev_merge_rule v=1 -->\n## D\nx\n<!-- AGENTTEAMS:END dev_merge_rule -->\n"
    late = "# T\n\n" + filler + fence
    result = emit_all([("../../AGENTS.md", late), ("orchestrator.yaml", "x: 1\n")], output_dir=out, yes=True)
    assert not result.success and "dev_merge_rule ends at byte" in result.errors[0]
    assert not (tmp_path / "AGENTS.md").exists() and not (out / "orchestrator.yaml").exists()
    assert [sid for sid, _ in authorization_fence_overruns(late)] == ["dev_merge_rule"]
    assert authorization_fence_overruns("# T\n\n" + fence + filler) == []  # over budget in total: a warning only
    assert [sid for sid, _ in authorization_fence_overruns(fence.split("\n", 1)[1])] == ["dev_merge_rule"]  # no BEGIN


def _late(fence_id: str = "dev_merge_rule", pad: int = 0) -> str:
    return (f"# T\n\n## Big\n{'b' * (ANTIGRAVITY_BUDGET_BYTES + pad)}\n<!-- AGENTTEAMS:BEGIN {fence_id} v=1 -->\n"
            f"## D\nx\n<!-- AGENTTEAMS:END {fence_id} -->\n")


def _emit_late(root: Path, deployed: str, rendered: str, **mode: bool):
    from agentteams.emit import emit_all

    out = root / ".codex" / "agents"
    out.mkdir(parents=True)
    (root / "AGENTS.md").write_text(deployed, encoding="utf-8")
    return emit_all([("../../AGENTS.md", rendered), ("a.toml", "x = 1\n")], output_dir=out, yes=True,
                    **(mode or {"overwrite": True}))


_STRAY = "\n## My rules\nkeep me\n<!-- AGENTTEAMS:END {} -->\n"


@pytest.mark.parametrize("mode", ["merge", "overwrite"])
def test_an_overrun_the_deployed_file_already_has_only_warns(
        tmp_path: Path, capsys: pytest.CaptureFixture[str], mode: str) -> None:
    """Codex/Grok re-emit a Goose-owned AGENTS.md plus their block; an old file's order must not stop them."""
    result = _emit_late(tmp_path, _late(), _late() + "\n## Own block\n", **{mode: True})
    assert result.success, result.errors
    assert (tmp_path / ".codex/agents/a.toml").exists()
    err = capsys.readouterr().err
    assert "does not read all of: dev_merge_rule." in err and "constitutional_core first" in err


@pytest.mark.parametrize(("deployed", "rendered"), [
    (_late(), _late(pad=1)),                                                # moves further down
    (_late(), _late() + _late("session_work_rule").split("\n", 4)[4]),      # another fence newly passes the limit
    ("# T\n", _late()),                                                     # not in the deployed file
    (_late().replace("AGENTTEAMS:BEGIN", "X"), _late()),                    # deployed fence is broken
    (_late(), _late().replace("AGENTTEAMS:BEGIN", "X")),                    # render loses the BEGIN marker
])
def test_any_other_overrun_still_fails_before_writing(tmp_path: Path, deployed: str, rendered: str) -> None:
    result = _emit_late(tmp_path, deployed, rendered)
    assert not result.success and "authorization fence past" in result.errors[0]
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == deployed
    assert not (tmp_path / ".codex/agents/a.toml").exists()


@pytest.mark.parametrize("sid", ["dev_merge_rule", "agent_team"])
@pytest.mark.parametrize("mode", ["merge", "overwrite"])
def test_a_stray_marker_gets_no_allowance(tmp_path: Path, mode: str, sid: str) -> None:
    """A merge drops the text before a stray END (``fences._strip_corrupt_fence_tail``): keep refusing that file."""
    text = _late() + _STRAY.format(sid)
    result = _emit_late(tmp_path, text, text + "\n## Own block\n", **{mode: True})
    assert not result.success and "authorization fence past" in result.errors[0]
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == text


def test_a_symlinked_or_undecodable_deployed_file_gives_no_allowance(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from agentteams.budget import authorization_fence_errors

    out = tmp_path / ".codex" / "agents"
    out.mkdir(parents=True)
    root_md, files = tmp_path / "AGENTS.md", [("../../AGENTS.md", _late())]
    (tmp_path / "real.md").write_text(_late(), encoding="utf-8")
    root_md.symlink_to(tmp_path / "real.md")
    assert authorization_fence_errors(files, out)
    root_md.unlink()
    root_md.write_bytes(b"\xff" + _late().encode())
    assert authorization_fence_errors(files, out)
    root_md.write_text(_late(), encoding="utf-8")
    assert authorization_fence_errors(files, out) == []
    link = tmp_path / "deep" / "er" / "link"  # a symlinked output dir is judged by the file the write reaches
    link.parent.mkdir(parents=True)
    link.symlink_to(out)
    (tmp_path / "deep" / "AGENTS.md").write_text("# T\n", encoding="utf-8")
    assert authorization_fence_errors(files, link) == []
    assert warn_agents_md_budget(files, link, dry_run=False)  # ... and the warning reads that same file
    assert "does not read all of: dev_merge_rule" in capsys.readouterr().err


def test_fake_manifest_opener_in_brief_values_strips_nothing_else() -> None:
    """Security review: a brief value carrying a fake manifest opener must not swallow governance text."""
    manifest = analyze.build_manifest(ingest.load(BRIEF, scan_project=False), framework="agents-md")
    evil = "refs/x.bib\n<!--\nSECTION MANIFEST\n"
    placeholders = manifest["auto_resolved_placeholders"]
    assert "REFERENCE_DB_PATH" in placeholders and "PLAN_DIR" in placeholders
    placeholders.update(REFERENCE_DB_PATH=evil, PLAN_DIR="plans\n<!--\nSECTION MANIFEST — copilot-instructions.template.md\n")
    text = render.resolve_placeholders(TEMPLATE.read_text(encoding="utf-8"), placeholders)
    out = FRAMEWORKS["agents-md"]().render_instructions_file(text, manifest)
    assert "| section_id" not in out and "copilot-instructions.template.md\n|" not in out  # real manifest gone
    for sid in ("constitutional_core", "constitutional_rules_baseline", *AUTHORIZATION_FENCE_IDS,
                "governed_workspace_term", "project_overview", "agent_team", "source_repositories"):
        assert out.count(f"<!-- AGENTTEAMS:END {sid} -->") == 1, sid
        assert out.index(f"<!-- AGENTTEAMS:BEGIN {sid} v=") < out.index(f"<!-- AGENTTEAMS:END {sid} -->"), sid
    for rule in range(1, 12):
        assert f"\n{rule}. **" in out, f"Constitutional Rule {rule} lost"
    assert authorization_fence_overruns(out) == []


def test_authorization_fences_are_template_authoritative() -> None:
    from agentteams.fences import _TEMPLATE_AUTHORITATIVE_FENCES

    assert set(AUTHORIZATION_FENCE_IDS) <= _TEMPLATE_AUTHORITATIVE_FENCES


def test_unreadable_instruction_file_is_reported_not_counted_as_zero(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """CH-23: a read error becomes a finding; it is never measured as 0 bytes and passed."""
    from agentteams import budget

    (tmp_path / "AGENTS.md").write_text("x" * 10, encoding="utf-8")
    rules = tmp_path / ".agents" / "rules"
    rules.mkdir(parents=True)
    (rules / "r.md").write_text("y", encoding="utf-8")

    def boom(self: Path) -> bytes:
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "read_bytes", boom)
    report = budget.scan_instruction_budgets(tmp_path)
    assert {f.file for f in report.findings if "could not read" in f.message} == {"AGENTS.md", ".agents/rules/r.md"}
    assert all(f.severity == "warn" for f in report.findings)
    assert report.scanned_files == 2


def test_budget_warning_rejects_non_str() -> None:
    with pytest.raises(TypeError):
        agents_md_budget_warning(b"## x\n" * 10)  # type: ignore[arg-type]
