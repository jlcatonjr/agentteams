"""D6b: root AGENTS.md size — a ratchet on the generator-fixed part, and the advisory generation warning.

The requested 24,000-byte budget (``ANTIGRAVITY_BUDGET_BYTES``) cannot be guaranteed: a team's brief and its
operator text add to what the generator writes. So generation only warns above it, and this test keeps the part
the generator controls from growing unnoticed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agentteams import analyze, ingest, render
from agentteams.budget import agents_md_budget_warning, warn_agents_md_budget
from agentteams.frameworks._agents_md_ownership import codex_write_policy_block
from agentteams.frameworks.antigravity import antigravity_runtime_block
from agentteams.frameworks.grok import grok_runtime_block
from agentteams.frameworks.registry import FRAMEWORKS
from agentteams.rules_projection import ANTIGRAVITY_BUDGET_BYTES

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "agentteams" / "templates" / "copilot-instructions.template.md"
BRIEF = ROOT / "examples" / "research-project" / "brief.json"

#: Bytes of a fully co-owned root AGENTS.md (goose render + every co-owner fence) for the reference brief,
#: recorded after the D6c shrink (was 30,911 before it; includes +174 B for the pre-trust lines that security
#: review F2 kept in grok_runtime). LOWER this when you shrink the generator's text.
#: Raising it needs a reason in the CHANGELOG: every byte here lands in every team's AGENTS.md.
GENERATOR_FIXED_BASELINE = 28_529


@pytest.fixture(scope="module")
def co_owned_agents_md() -> str:
    manifest = analyze.build_manifest(ingest.load(BRIEF, scan_project=False), framework="goose")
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
