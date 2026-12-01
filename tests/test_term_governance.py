"""The governance term register and its two checks over the templates (#548 PR B, bl48-64)."""
from __future__ import annotations

import copy
import shutil
from pathlib import Path

import pytest

from agentteams import term_governance as tg

MARKED = "universal/instruction-authority.reference.template.md"


@pytest.fixture()
def tree(tmp_path: Path) -> Path:
    """The two core files and the marked reference, copied from the shipped templates."""
    for rel in (*tg.CORE_FILES, MARKED):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tg.TEMPLATES / rel, tmp_path / rel)
    return tmp_path


def _codes(found: list) -> list[str]:
    return [code for code, _ in found]


def test_shipped_templates_pass() -> None:
    assert tg.check_templates() == []


def test_shipped_register_is_complete_and_well_formed() -> None:
    reg = tg.load_register()
    assert tg.register_findings(reg) == []
    assert {t["id"] for t in reg["terms"]} >= set(tg.REQUIRED)


def test_c5_restatements_are_identical(tree: Path) -> None:
    assert tg.restatement_findings(tree) == []
    path = tree / MARKED
    text = path.read_text(encoding="utf-8")
    marked = text.index("<!-- term-restatement: C-5 -->")
    i = text.index("*before*", marked)
    path.write_text(text[:i] + "*bef0re*" + text[i + 8:], encoding="utf-8")  # one byte, inside the marked copy
    found = tg.restatement_findings(tree)
    assert _codes(found) == ["RESTATE"] and "differs from the fenced constitutional core" in found[0][1]


def test_the_pre_fix_wording_is_caught(tree: Path) -> None:
    path = tree / MARKED
    canon = tg.canonical_principle((tree / tg.CORE_FILES[0]).read_text(encoding="utf-8"), "C-5")
    drifted = ("- **C-5 Clearance precedes destruction.** Destructive, bulk, and cross-repository actions require\n"
               "  a clearance recorded before execution, not after.\n")
    path.write_text(path.read_text(encoding="utf-8").replace(canon, drifted), encoding="utf-8")
    assert _codes(tg.restatement_findings(tree)) == ["RESTATE"]


def test_removing_the_markers_is_a_finding(tree: Path) -> None:
    path = tree / MARKED
    text = path.read_text(encoding="utf-8").replace("<!-- term-restatement: C-5 -->\n", "")
    path.write_text(text.replace("<!-- /term-restatement -->\n", ""), encoding="utf-8")
    found = tg.restatement_findings(tree)
    assert _codes(found) == ["RESTATE"] and "lost its term-restatement markers" in found[0][1]


def test_unclosed_and_unknown_markers_are_findings(tree: Path) -> None:
    extra = tree / "domain" / "x.template.md"
    extra.parent.mkdir()
    extra.write_text("<!-- term-restatement: C-9 -->\nx\n<!-- /term-restatement -->\n"
                     "<!-- term-restatement: C-5 -->\nno close\n", encoding="utf-8")
    msgs = [m for _, m in tg.restatement_findings(tree)]
    assert any("unknown principle 'C-9'" in m for m in msgs) and any("no closing marker" in m for m in msgs)


def test_fenced_cores_that_disagree_are_a_finding(tree: Path) -> None:
    path = tree / tg.CORE_FILES[1]
    path.write_text(path.read_text(encoding="utf-8").replace("not after.", "not later.", 1), encoding="utf-8")
    assert any("C-5: the fenced constitutional cores" in m for _, m in tg.restatement_findings(tree))


def test_citation_is_not_a_restatement(tree: Path) -> None:
    extra = tree / "domain" / "x.template.md"
    extra.parent.mkdir()
    extra.write_text("It never replaces a recorded clearance (C-5) and cites C-5 by name.\n", encoding="utf-8")
    assert tg.restatement_findings(tree) == []


def test_bare_tier_outside_authority_sense_is_flagged(tmp_path: Path) -> None:
    reg = tg.load_register()
    (tmp_path / "domain").mkdir()
    doc = tmp_path / "domain" / "x.template.md"
    doc.write_text("Pick a tier.\n- Tier 1 (low risk)\n- see tier-2 and tiers 3\n", encoding="utf-8")
    found = tg.bare_tier_findings(tmp_path, reg)
    assert _codes(found) == ["TIER"] * 3 and found[0][1].startswith("domain/x.template.md:2:")
    # Controls: a qualified label, a code-span literal, and the authority sense where the register allows it.
    doc.write_text("authority tier 1, Risk tier 2, source-tier 3, `## Capture (Tier-1)`\n", encoding="utf-8")
    assert tg.bare_tier_findings(tmp_path, reg) == []
    allowed = tmp_path / "universal" / "security.template.md"
    allowed.parent.mkdir()
    allowed.write_text("Generated rule detail is Tier 4 (C-4).\n", encoding="utf-8")
    assert tg.bare_tier_findings(tmp_path, reg) == []


def test_register_entry_required() -> None:
    reg = copy.deepcopy(tg.load_register())
    reg["terms"] = [t for t in reg["terms"] if t["id"] != "governed-workspace"]
    reg["allow"] = [a for a in reg["allow"] if a["term"] != "governed-workspace"]
    assert ("GOVREG", "required term 'governed-workspace' has no register entry with a definition") in \
        tg.register_findings(reg)


def test_register_with_another_schema_is_refused() -> None:
    reg = dict(tg.load_register(), schema="something-else")
    assert _codes(tg.register_findings(reg)) == ["SCHEMA"]


def test_governed_workspace_definition_is_fenced_and_referenced() -> None:
    instr = (tg.TEMPLATES / "copilot-instructions.template.md").read_text(encoding="utf-8")
    assert "<!-- AGENTTEAMS:BEGIN governed_workspace_term v=1 -->\n## Governed workspace\n" in instr
    assert "In a governed workspace (defined under *Governed workspace* below)" in instr
    security = (tg.TEMPLATES / "universal" / "security.template.md").read_text(encoding="utf-8")
    assert "exempts nothing in a governed workspace (see the constitution)" in security
    from agentteams.fences import _TEMPLATE_AUTHORITATIVE_FENCES
    assert "governed_workspace_term" in _TEMPLATE_AUTHORITATIVE_FENCES


def test_main_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert tg.main([]) == 0
    (tmp_path / "x.template.md").write_text("Tier 9\n", encoding="utf-8")
    assert tg.main([str(tmp_path)]) == 1
    assert "DEFECT[TIER]" in capsys.readouterr().out


def test_a_lone_backtick_does_not_hide_a_later_bare_tier(tmp_path: Path) -> None:
    """A code span closes on its own line only: one stray backtick must not swallow the prose after it (H2)."""
    reg = tg.load_register()
    (tmp_path / "domain").mkdir()
    doc = tmp_path / "domain" / "x.template.md"
    doc.write_text("A stray ` backtick here.\n\nMore prose.\n- Tier 2 (medium risk)\n`closing` on another line\n",
                   encoding="utf-8")
    found = tg.bare_tier_findings(tmp_path, reg)
    assert [m.split(":")[1] for _, m in found] == ["4"]


def test_what_the_tier_check_lets_through(tmp_path: Path) -> None:
    """The ceiling, pinned: words, roman numerals, fenced blocks and non-template files pass (H7)."""
    reg = tg.load_register()
    (tmp_path / "x.template.md").write_text("Tier one and Tier II.\n```\nTier 3\n```\n", encoding="utf-8")
    (tmp_path / "notes.md").write_text("Tier 4\n", encoding="utf-8")
    assert tg.bare_tier_findings(tmp_path, reg) == []
