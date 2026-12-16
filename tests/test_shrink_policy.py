"""Tests for T2.D5 shrink_policy behaviour in agentteams.emit.emit_all."""

from __future__ import annotations

from pathlib import Path

from agentteams import emit


# A minimal fenced file whose existing body contains backtick identifiers
# that the new render drops — triggers _detect_fence_shrink rule (c).
EXISTING = """# Demo

Outside-fence content.

<!-- AGENTTEAMS:BEGIN demo v=1 -->
- item one referencing `CVE-2024-AAAA`
- item two referencing `CVE-2024-BBBB`
- item three referencing `CVE-2024-CCCC`
- item four referencing `CVE-2024-DDDD`
<!-- AGENTTEAMS:END demo -->

More outside content.
"""

NEW_RENDER = """# Demo

Outside-fence content.

<!-- AGENTTEAMS:BEGIN demo v=1 -->
- item one
<!-- AGENTTEAMS:END demo -->

More outside content.
"""


def _setup(tmp_path: Path) -> Path:
    target = tmp_path / "demo.agent.md"
    target.write_text(EXISTING, encoding="utf-8")
    return target


def test_warn_writes_smaller_content(tmp_path):
    target = _setup(tmp_path)
    result = emit.emit_all(
        [("demo.agent.md", NEW_RENDER)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        shrink_policy="warn",
    )
    assert result.notices, "warn should still surface notices"
    assert not result.shrink_blocked
    body = target.read_text(encoding="utf-8")
    assert "CVE-2024-AAAA" not in body  # shrink occurred
    assert "item one" in body


def test_halt_skips_write_and_records_blocked(tmp_path):
    target = _setup(tmp_path)
    result = emit.emit_all(
        [("demo.agent.md", NEW_RENDER)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        shrink_policy="halt",
    )
    assert result.notices, "halt should still surface notices for visibility"
    assert result.shrink_blocked == [str(target)]
    body = target.read_text(encoding="utf-8")
    # Original CVE refs preserved because the write was refused.
    assert "CVE-2024-AAAA" in body
    assert "CVE-2024-DDDD" in body


def test_dry_run_halt_preflight_lists_blocked_without_writing(tmp_path):
    """T5.1 / IV.1: dry-run + halt populates shrink_blocked with the file
    that a real run would refuse to write, without touching the file.
    """
    target = _setup(tmp_path)
    original_bytes = target.read_bytes()
    result = emit.emit_all(
        [("demo.agent.md", NEW_RENDER)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        dry_run=True,
        shrink_policy="halt",
    )
    assert result.notices
    assert str(target) in result.shrink_blocked
    # File must be byte-identical to before — dry-run never writes.
    assert target.read_bytes() == original_bytes


def test_preserve_keeps_enriched_body_and_is_default(tmp_path):
    """Respectful update: the default 'preserve' policy keeps the richer
    existing fence body instead of overwriting it with the thinner render,
    surfaces a notice, writes no sidecar, and blocks nothing."""
    target = _setup(tmp_path)
    result = emit.emit_all(
        [("demo.agent.md", NEW_RENDER)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        # shrink_policy omitted on purpose — 'preserve' is the default.
    )
    body = target.read_text(encoding="utf-8")
    # Enriched concrete refs survive — nothing lost.
    assert "CVE-2024-AAAA" in body
    assert "CVE-2024-DDDD" in body
    # The thin template body was NOT applied to the shrinking fence.
    assert body.count("item one") == 1 and "item two" in body
    # Visible, non-blocking notice with the preserve wording.
    assert result.notices
    assert any("retained existing enriched body" in n for n in result.notices)
    assert not result.shrink_blocked


def test_preserve_still_updates_non_shrinking_fences(tmp_path):
    """preserve must not freeze the whole file: fences that don't shrink still
    receive their template updates."""
    existing = (
        "# Demo\n\n"
        "<!-- AGENTTEAMS:BEGIN rich v=1 -->\n"
        "- keep `CVE-2024-AAAA`\n- keep `CVE-2024-BBBB`\n"
        "- keep `CVE-2024-CCCC`\n- keep `CVE-2024-DDDD`\n"
        "<!-- AGENTTEAMS:END rich -->\n\n"
        "<!-- AGENTTEAMS:BEGIN plain v=1 -->\n"
        "old plain body\n"
        "<!-- AGENTTEAMS:END plain -->\n"
    )
    new_render = (
        "# Demo\n\n"
        "<!-- AGENTTEAMS:BEGIN rich v=1 -->\n"
        "- only one\n"
        "<!-- AGENTTEAMS:END rich -->\n\n"
        "<!-- AGENTTEAMS:BEGIN plain v=1 -->\n"
        "new improved plain body with more detail and guidance\n"
        "<!-- AGENTTEAMS:END plain -->\n"
    )
    target = tmp_path / "demo.agent.md"
    target.write_text(existing, encoding="utf-8")
    result = emit.emit_all(
        [("demo.agent.md", new_render)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        shrink_policy="preserve",
    )
    body = target.read_text(encoding="utf-8")
    # Shrinking fence preserved...
    assert "CVE-2024-AAAA" in body and "CVE-2024-DDDD" in body
    # ...while the non-shrinking fence was updated to the new template body.
    assert "new improved plain body" in body
    assert "old plain body" not in body
    assert not result.shrink_blocked


def test_allow_writes_silently(tmp_path):
    target = _setup(tmp_path)
    result = emit.emit_all(
        [("demo.agent.md", NEW_RENDER)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        shrink_policy="allow",
    )
    assert not result.notices, "allow should suppress notices"
    assert not result.shrink_blocked
    body = target.read_text(encoding="utf-8")
    assert "CVE-2024-AAAA" not in body  # shrink occurred silently


# ---------------------------------------------------------------------------
# Security-owned fences: the template wins, even under shrink-policy=preserve
#
# `preserve` resolves in favour of on-disk content whenever the template's body looks
# materially smaller. For most fences that is right — it protects operator enrichment.
# For a security contract it inverts the trust: the mechanism cannot distinguish
# enrichment from tampering, because they are the same operation, and appending a
# backticked token to a fenced security region is enough to suppress the update
# indefinitely while a notice scrolls past each run.
#
# Deliberately a SEPARATE set from `_LIVE_DATA_FENCES`. That one means "upstream feed
# rotation is expected", which is a different claim; conflating them would obscure both.
# ---------------------------------------------------------------------------


def test_security_owned_fence_is_not_preserved_on_shrink():
    """A security fence takes the template's body even when preserve is on."""
    from agentteams.fences import _TEMPLATE_AUTHORITATIVE_FENCES, _merge_fenced_content

    sid = sorted(_TEMPLATE_AUTHORITATIVE_FENCES)[0]
    template = (
        f"<!-- AGENTTEAMS:BEGIN {sid} v=1 -->\n"
        "S-1 the authoritative rule.\n"
        f"<!-- AGENTTEAMS:END {sid} -->\n"
    )
    # On disk: same fence, but padded so the template looks like a material shrink.
    on_disk = (
        f"<!-- AGENTTEAMS:BEGIN {sid} v=1 -->\n"
        "S-1 the authoritative rule.\n"
        + "".join(f"- `extra/path/{i}.md` appended content\n" for i in range(12))
        + f"<!-- AGENTTEAMS:END {sid} -->\n"
    )
    result = _merge_fenced_content(template, on_disk, preserve_on_shrink=True)
    assert sid not in result.sections_preserved, (
        f"{sid} was preserved from disk; a security-owned fence must take the template's "
        "body, or padding it is enough to suppress the update forever"
    )
    assert "extra/path/0.md" not in result.merged_content, "the padded on-disk body survived"


def test_ordinary_fence_is_still_preserved_on_shrink():
    """The protection for operator enrichment is unchanged."""
    from agentteams.fences import _TEMPLATE_AUTHORITATIVE_FENCES, _merge_fenced_content

    sid = "routing_table_rows"
    assert sid not in _TEMPLATE_AUTHORITATIVE_FENCES
    template = f"<!-- AGENTTEAMS:BEGIN {sid} v=1 -->\nshort.\n<!-- AGENTTEAMS:END {sid} -->\n"
    on_disk = (
        f"<!-- AGENTTEAMS:BEGIN {sid} v=1 -->\nshort.\n"
        + "".join(f"- `enriched/{i}.md` operator content\n" for i in range(12))
        + f"<!-- AGENTTEAMS:END {sid} -->\n"
    )
    result = _merge_fenced_content(template, on_disk, preserve_on_shrink=True)
    assert sid in result.sections_preserved, "operator enrichment must still be protected"


# ---------------------------------------------------------------------------
# additive shrink-policy: splice NEW heading-delimited sub-sections into an
# enriched fence, preserving the enriched body verbatim (strict superset).
# ---------------------------------------------------------------------------

# An enriched, project-extensible fence (`available_workflows` itself is template-owned now, so a
# stand-in id is used): only through Workflow 11, and Workflow 11
# carries a project-specific concrete ref (`reports/`) that the fresh template lacks —
# so a plain re-render both shrinks (loses the ref) AND fails to add the new workflows.
_WF_EXISTING = (
    "# Orchestrator\n\n"
    "<!-- AGENTTEAMS:BEGIN workflow_notes_demo v=2 -->\n"
    "### Workflow 10: Plan\nDraft the plan.\n\n"
    "### Workflow 11: Final Check\nVerify output in `reports/` before closeout.\n"
    "<!-- AGENTTEAMS:END workflow_notes_demo -->\n\n"
    "Outside-fence project notes.\n"
)
# Fresh render: generic Workflow 11 (no `reports/`) + three brand-new workflows.
_WF_NEW = (
    "# Orchestrator\n\n"
    "<!-- AGENTTEAMS:BEGIN workflow_notes_demo v=2 -->\n"
    "### Workflow 10: Plan\nDraft the plan.\n\n"
    "### Workflow 11: Final Check\nVerify output before closeout.\n\n"
    "### Workflow 12: Spawn-Authority Query Funnel\nFunnel spawn requests.\n\n"
    "### Workflow 13: Scoped Child Orchestrator\nSpawn a scoped child.\n\n"
    "### Workflow 14: Management Directives\nStatus/identity check-in at every pause.\n"
    "<!-- AGENTTEAMS:END workflow_notes_demo -->\n\n"
    "Outside-fence project notes.\n"
)


def test_additive_splices_new_subsections_preserving_enrichment(tmp_path):
    """additive delivers new heading-delimited sub-sections into an enriched fence
    while keeping the enriched body verbatim — the exact fleet-propagation case."""
    target = tmp_path / "orchestrator.agent.md"
    target.write_text(_WF_EXISTING, encoding="utf-8")
    result = emit.emit_all(
        [("orchestrator.agent.md", _WF_NEW)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        shrink_policy="additive",
    )
    body = target.read_text(encoding="utf-8")
    # Enrichment preserved (nothing dropped) ...
    assert "reports/" in body
    assert "Verify output in `reports/` before closeout." in body
    # ... AND the new sub-sections were delivered ...
    assert "Workflow 12" in body and "Workflow 13" in body and "Workflow 14" in body
    assert "Status/identity check-in at every pause." in body
    # ... in render order, after the enriched Workflow 11.
    assert (body.index("Workflow 11") < body.index("Workflow 12")
            < body.index("Workflow 13") < body.index("Workflow 14"))
    # Outside-fence content untouched; nothing blocked.
    assert "Outside-fence project notes." in body
    assert not result.shrink_blocked


def test_additive_falls_back_to_preserve_when_no_new_subsection(tmp_path):
    """When a shrink has no new heading-delimited sub-section to add, additive keeps
    the enriched body (like preserve) rather than dropping it."""
    existing = (
        "<!-- AGENTTEAMS:BEGIN demo v=1 -->\n"
        "### Section A\nKeep `enriched/a.md` and `enriched/b.md` and `enriched/c.md`.\n"
        "<!-- AGENTTEAMS:END demo -->\n"
    )
    new_render = (
        "<!-- AGENTTEAMS:BEGIN demo v=1 -->\n"
        "### Section A\nThinner.\n"
        "<!-- AGENTTEAMS:END demo -->\n"
    )
    target = tmp_path / "demo.agent.md"
    target.write_text(existing, encoding="utf-8")
    result = emit.emit_all(
        [("demo.agent.md", new_render)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        shrink_policy="additive",
    )
    body = target.read_text(encoding="utf-8")
    assert "enriched/a.md" in body and "enriched/c.md" in body  # nothing lost
    assert "Thinner." not in body                                # thin body not applied
    assert not result.shrink_blocked


def test_additive_respects_template_authoritative_fence():
    """A template-authoritative (security-owned) fence still takes the template body
    under additive — padding it must not suppress the update, same as preserve."""
    from agentteams.fences import _TEMPLATE_AUTHORITATIVE_FENCES, _merge_fenced_content

    sid = sorted(_TEMPLATE_AUTHORITATIVE_FENCES)[0]
    template = f"<!-- AGENTTEAMS:BEGIN {sid} v=1 -->\n### New\ncanonical body.\n<!-- AGENTTEAMS:END {sid} -->\n"
    on_disk = (
        f"<!-- AGENTTEAMS:BEGIN {sid} v=1 -->\n### Old\n"
        + "".join(f"- `pad/{i}.md` padding\n" for i in range(12))
        + f"<!-- AGENTTEAMS:END {sid} -->\n"
    )
    result = _merge_fenced_content(template, on_disk, additive_on_shrink=True)
    assert sid not in result.sections_preserved
    assert "pad/0.md" not in result.merged_content
    assert "canonical body." in result.merged_content


def test_additive_merge_block_is_strict_superset():
    """The splice never drops a concrete ref or list item from the enriched body."""
    from agentteams.fences import _additive_merge_block, _detect_fence_shrink

    existing = (
        "<!-- AGENTTEAMS:BEGIN wf v=1 -->\n"
        "### Workflow 11\nRefs `a/x.md`, `b/y.md`, `c/z.md`.\n"
        "<!-- AGENTTEAMS:END wf -->\n"
    )
    new = (
        "<!-- AGENTTEAMS:BEGIN wf v=1 -->\n"
        "### Workflow 11\nRefs changed.\n\n### Workflow 12\nNew.\n"
        "<!-- AGENTTEAMS:END wf -->\n"
    )
    merged, n, _notices = _additive_merge_block("wf", existing, new)
    assert n == 1
    for ref in ("a/x.md", "b/y.md", "c/z.md"):
        assert ref in merged
    assert "Workflow 12" in merged
    # No shrink of the merged result versus the enriched original.
    assert _detect_fence_shrink("wf", existing, merged) is None


def test_additive_does_not_duplicate_on_post_colon_title_drift():
    """A parenthetical/detail drift after the colon must NOT make the template
    heading look brand new (which would silently duplicate the sub-section)."""
    from agentteams.fences import _additive_merge_block

    existing = (
        "<!-- AGENTTEAMS:BEGIN wf v=1 -->\n"
        "### Workflow 14: Management Directives (issue / honor)\n"
        "Enriched body referencing `reports/local.md`.\n"
        "<!-- AGENTTEAMS:END wf -->\n"
    )
    new = (
        "<!-- AGENTTEAMS:BEGIN wf v=1 -->\n"
        "### Workflow 14: Management Directives\nGeneric template body.\n"
        "<!-- AGENTTEAMS:END wf -->\n"
    )
    merged, n, _notices = _additive_merge_block("wf", existing, new)
    # Same Workflow 14 → NOT treated as new; no duplicate spliced.
    assert n == 0
    assert merged.count("Workflow 14") == 1
    assert "reports/local.md" in merged  # enrichment intact


# ---------------------------------------------- remediation halt-shrink-kept-fence-silently (2026-12-03)
def test_halt_writes_no_sidecar_and_says_the_file_was_kept(tmp_path):
    """A halted file loses nothing, so it gets no .lost sidecar and no "recovery" line, and says it was kept."""
    target = _setup(tmp_path)
    before = target.read_bytes()
    backup = tmp_path / "bak"
    backup.mkdir()
    result = emit.emit_all([("demo.agent.md", NEW_RENDER)], output_dir=tmp_path, merge=True, yes=True,
                           shrink_policy="halt", backup_path=backup)
    assert target.read_bytes() == before
    assert not list(backup.rglob("*.lost.*")), "nothing was replaced, so nothing may claim to be recovered"
    lines = [n for n in result.notices if n.startswith("demo.agent.md:")]
    assert lines and all("held back: --shrink-policy=halt kept this fence's current body" in n for n in lines)
    assert not any("recovery:" in n for n in lines)


def test_warn_still_writes_its_sidecar(tmp_path):
    """Control: under warn the body is replaced, so the sidecar and its recovery line are kept."""
    _setup(tmp_path)
    backup = tmp_path / "bak"
    backup.mkdir()
    result = emit.emit_all([("demo.agent.md", NEW_RENDER)], output_dir=tmp_path, merge=True, yes=True,
                           shrink_policy="warn", backup_path=backup)
    assert list(backup.rglob("*.lost.demo.*"))
    assert any("recovery:" in n for n in result.notices) and not any("not written" in n for n in result.notices)


def _args(**kw):
    import argparse

    return argparse.Namespace(**{"dry_run": False, "fail_on_legacy_skip": False, **kw})


def test_a_real_run_that_halted_exits_non_zero(tmp_path, capsys):
    """A halted file kept its old body; exit 0 let that pass unnoticed. A dry run only previews, so it stays 0."""
    from agentteams.cli.exit_codes import _finalize_exit_code

    target = _setup(tmp_path)
    result = emit.emit_all([("demo.agent.md", NEW_RENDER)], output_dir=tmp_path, merge=True, yes=True,
                           shrink_policy="halt")
    assert result.success and result.shrink_blocked
    assert _finalize_exit_code(result, _args()) == 1
    assert "held back shrinking fence(s) in 1 file(s)" in capsys.readouterr().err and str(target) in result.shrink_blocked
    assert _finalize_exit_code(result, _args(dry_run=True)) == 0
    clean = emit.emit_all([("demo.agent.md", NEW_RENDER)], output_dir=tmp_path, merge=True, yes=True,
                          shrink_policy="warn")
    assert _finalize_exit_code(clean, _args()) == 0


def test_dry_run_halt_preview_says_the_real_run_refuses_without_a_sidecar(tmp_path):
    """The preview must match the real run: held back, no sidecar, exit 1 (not 'preserved in a sidecar')."""
    _setup(tmp_path)
    result = emit.emit_all([("demo.agent.md", NEW_RENDER)], output_dir=tmp_path, merge=True, yes=True,
                           dry_run=True, shrink_policy="halt")
    lines = [n for n in result.notices if "demo.agent.md" in n and "real run" in n]
    assert lines and all("hold back this fence" in n and "no .lost sidecar" in n for n in lines)
    assert not any("preserved in a .lost" in n for n in lines)


def test_halt_holds_back_shrinking_fence_and_updates_non_halting_fence(tmp_path):
    """F9-A: under halt, a shrinking fence is held back while non-halting fences update; exit stays 1."""
    from agentteams import update_report
    from agentteams.cli.exit_codes import _finalize_exit_code

    existing = (
        "# Demo\n\n"
        "<!-- AGENTTEAMS:BEGIN rich v=1 -->\n"
        "- keep `CVE-2024-AAAA`\n- keep `CVE-2024-BBBB`\n"
        "- keep `CVE-2024-CCCC`\n- keep `CVE-2024-DDDD`\n"
        "<!-- AGENTTEAMS:END rich -->\n\n"
        "<!-- AGENTTEAMS:BEGIN plain v=1 -->\n"
        "old plain body\n"
        "<!-- AGENTTEAMS:END plain -->\n"
    )
    new_render = (
        "# Demo\n\n"
        "<!-- AGENTTEAMS:BEGIN rich v=1 -->\n"
        "- only one\n"
        "<!-- AGENTTEAMS:END rich -->\n\n"
        "<!-- AGENTTEAMS:BEGIN plain v=1 -->\n"
        "new improved plain body with more detail and guidance\n"
        "<!-- AGENTTEAMS:END plain -->\n"
    )
    target = tmp_path / "demo.agent.md"
    target.write_text(existing, encoding="utf-8")
    backup = tmp_path / "bak"
    backup.mkdir()

    dry = emit.emit_all(
        [("demo.agent.md", new_render)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        dry_run=True,
        shrink_policy="halt",
        backup_path=backup,
    )
    assert str(target) in dry.shrink_blocked
    assert dry.dry_run_report is not None
    entry = dry.dry_run_report.entries[0]
    assert entry.action == "MERGE"
    assert {"fence_id": "rich", "action": "halted"} in entry.fence_actions
    assert {"fence_id": "plain", "action": "replaced"} in entry.fence_actions

    result = emit.emit_all(
        [("demo.agent.md", new_render)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        shrink_policy="halt",
        backup_path=backup,
    )
    body = target.read_text(encoding="utf-8")
    assert "CVE-2024-AAAA" in body and "CVE-2024-DDDD" in body
    assert "new improved plain body" in body and "old plain body" not in body
    assert result.shrink_blocked == [str(target)]
    assert str(target) in result.merged
    assert str(target) not in result.unchanged
    assert result.sections_preserved == []
    assert not list(backup.rglob("*.lost.rich.*"))
    assert "PASS: preserved" not in update_report.build_report(result)
    assert _finalize_exit_code(result, _args()) == 1


def test_halt_partial_writes_sidecar_only_for_replaced_fence(tmp_path):
    """Security Condition 2: replaced shrinking fences write .lost sidecars; halted fences do not."""
    from agentteams import shrink_allow

    halted_block = (
        "<!-- AGENTTEAMS:BEGIN sec_a v=1 -->\n"
        "- keep `a1.py`\n- keep `a2.py`\n- keep `a3.py`\n"
        "<!-- AGENTTEAMS:END sec_a -->\n"
    )
    released_block = (
        "<!-- AGENTTEAMS:BEGIN sec_b v=1 -->\n"
        "- keep `b1.py`\n- keep `b2.py`\n- keep `b3.py`\n"
        "<!-- AGENTTEAMS:END sec_b -->\n"
    )
    existing = f"# Demo\n\n{halted_block}\n{released_block}"
    new_render = (
        "# Demo\n\n"
        "<!-- AGENTTEAMS:BEGIN sec_a v=1 -->\n- one\n<!-- AGENTTEAMS:END sec_a -->\n\n"
        "<!-- AGENTTEAMS:BEGIN sec_b v=1 -->\n- one\n<!-- AGENTTEAMS:END sec_b -->\n"
    )
    target = tmp_path / "demo.agent.md"
    target.write_text(existing, encoding="utf-8")
    backup = tmp_path / "bak"
    backup.mkdir()
    allow_key = shrink_allow.key("demo.agent.md", "sec_b", released_block)

    result = emit.emit_all(
        [("demo.agent.md", new_render)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        shrink_policy="halt",
        backup_path=backup,
        shrink_allow=frozenset({allow_key}),
    )
    body = target.read_text(encoding="utf-8")
    assert "`a1.py`" in body
    assert "`b1.py`" not in body
    assert result.shrink_blocked == [str(target)]
    assert str(target) not in result.unchanged
    assert list(backup.rglob("*.lost.sec_b.*"))
    assert not list(backup.rglob("*.lost.sec_a.*"))


def test_halt_whole_body_migration_holds_content_without_duplicate_fences(tmp_path):
    """Whole-body migration under halt refuses cleanly, keeps content intact, and does not duplicate."""
    from agentteams import fences, shrink_allow

    existing = (
        "---\nname: Demo\ndescription: Demo\ntools: ['read']\n---\n"
        "<!-- AGENTTEAMS:BEGIN content v=1 -->\n"
        "# Demo\n\n## Invariant Core\n\n- keep `x.py`\n"
        "<!-- AGENTTEAMS:END content -->\n"
    )
    new_render = (
        "---\nname: Demo\ndescription: Demo\ntools: ['read', 'search']\n---\n"
        "# Demo\n\n"
        "<!-- AGENTTEAMS:BEGIN invariant_core v=1 -->\n"
        "## Invariant Core\n\n- updated\n"
        "<!-- AGENTTEAMS:END invariant_core -->\n"
    )
    mr = fences._merge_fenced_content(new_render, existing, halt_on_shrink=True, rel_path="demo.agent.md")
    assert mr.shrink_halted == ["content"]
    assert mr.sections_preserved == []
    assert mr.lost_fence_bodies == {}
    assert mr.merged_content == existing
    assert any(n.startswith("fence 'content':") for n in mr.shrink_notices)
    assert "invariant_core" not in mr.merged_content

    target = tmp_path / "demo.agent.md"
    target.write_text(existing, encoding="utf-8")
    backup = tmp_path / "bak"
    backup.mkdir()

    dry = emit.emit_all(
        [("demo.agent.md", new_render)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        dry_run=True,
        shrink_policy="halt",
        backup_path=backup,
    )
    assert str(target) in dry.shrink_blocked
    assert dry.dry_run_report is not None
    assert dry.dry_run_report.entries[0].action == "UNCHANGED"

    res = emit.emit_all(
        [("demo.agent.md", new_render)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        shrink_policy="halt",
        backup_path=backup,
    )
    assert target.read_text(encoding="utf-8") == existing
    assert res.shrink_blocked == [str(target)]
    assert str(target) not in res.unchanged
    assert not list(backup.rglob("*.lost.*"))

    regions = fences._extract_fenced_regions(existing)
    assert isinstance(regions, dict)
    allow_key = shrink_allow.key("demo.agent.md", "content", regions["content"])
    released = emit.emit_all(
        [("demo.agent.md", new_render)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        shrink_policy="halt",
        backup_path=backup,
        shrink_allow=frozenset({allow_key}),
    )
    assert released.shrink_blocked == []
    assert "invariant_core" in target.read_text(encoding="utf-8")


def test_write_run_log_carries_forward_baseline_for_shrink_blocked(tmp_path):
    """Halted files in result.shrink_blocked carry forward fence_baseline and file_hashes in build-log.json."""
    import json
    import build_team
    from agentteams import fence_baseline as fb

    out = tmp_path / ".github" / "agents"
    (out / "references").mkdir(parents=True)
    halted_file = out / "demo.agent.md"
    block = "<!-- AGENTTEAMS:BEGIN sec v=1 -->\nold body\n<!-- AGENTTEAMS:END sec -->\n"
    halted_file.write_text(f"---\nname: Demo\n---\n{block}", encoding="utf-8")

    prior_digest = fb.digest(block)
    prior_log = {
        fb.BUILD_LOG_KEY: {"demo.agent.md": {"sec": prior_digest}},
        "front_matter_baseline": {"demo.agent.md": {"name": "Demo"}},
        "front_matter_baseline_version": 2,
    }
    (out / "references" / "build-log.json").write_text(json.dumps(prior_log), encoding="utf-8")

    manifest = {
        "project_name": "Demo",
        "framework": "copilot-vscode",
        "project_type": "software",
        "selected_archetypes": [],
        "components": [],
    }
    res = emit.EmitResult(
        merged=[str(halted_file)],
        shrink_blocked=[str(halted_file)],
        template_front_matter={"demo.agent.md": {"name": "Demo"}},
        template_fence_digests={"demo.agent.md": {"sec": "new_template_digest"}},
    )
    build_team._write_run_log(manifest, res, out)
    new_log = json.loads((out / "references" / "build-log.json").read_text(encoding="utf-8"))
    assert "demo.agent.md" in new_log["file_hashes"]
    assert new_log[fb.BUILD_LOG_KEY]["demo.agent.md"]["sec"] == prior_digest
    assert new_log["front_matter_baseline"]["demo.agent.md"]["name"] == "Demo"


def test_full_halt_still_emits_advisories_and_anchorless_notice_has_no_lost_suffix(tmp_path):
    """Wave 3: full halt surfaces front_matter_drift/deleted_constraint_notices; anchorless-append has no .lost suffix."""
    existing = (
        "---\nname: Demo\ntools: ['read']\n---\n"
        "<!-- AGENTTEAMS:BEGIN sec v=1 -->\n"
        "- keep `a.py`\n- keep `b.py`\n- keep `c.py`\n"
        "<!-- AGENTTEAMS:END sec -->\n\n"
        "Unfenced note.\n"
    )
    new_render = (
        "---\nname: Demo\ntools: ['read', 'search']\n---\n"
        "<!-- AGENTTEAMS:BEGIN sec v=1 -->\n- one\n<!-- AGENTTEAMS:END sec -->\n\n"
        "1. **Must never skip verification.**\n"
    )
    target = tmp_path / "demo.agent.md"
    target.write_text(existing, encoding="utf-8")

    dry_halt = emit.emit_all(
        [("demo.agent.md", new_render)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        dry_run=True,
        shrink_policy="halt",
    )
    assert any("front matter:" in n for n in dry_halt.notices)
    assert any("Must never skip verification." in n or "deleted" in n.lower() for n in dry_halt.notices)

    real_halt = emit.emit_all(
        [("demo.agent.md", new_render)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        shrink_policy="halt",
    )
    assert target.read_text(encoding="utf-8") == existing
    assert any("front matter:" in n for n in real_halt.notices)
    assert any("Must never skip verification." in n or "deleted" in n.lower() for n in real_halt.notices)

    # Anchorless-append notice in dry-run must NOT claim a .lost sidecar.
    anchorless_existing = (
        "<!-- AGENTTEAMS:BEGIN existing_only v=1 -->\nbody\n<!-- AGENTTEAMS:END existing_only -->\n"
    )
    anchorless_render = (
        "<!-- AGENTTEAMS:BEGIN brand_new v=1 -->\nnew\n<!-- AGENTTEAMS:END brand_new -->\n"
    )
    anchor_target = tmp_path / "anchor.agent.md"
    anchor_target.write_text(anchorless_existing, encoding="utf-8")
    dry_anchor = emit.emit_all(
        [("anchor.agent.md", anchorless_render)],
        output_dir=tmp_path,
        merge=True,
        yes=True,
        dry_run=True,
        shrink_policy="warn",
    )
    append_notices = [n for n in dry_anchor.notices if "no anchoring section found" in n]
    assert append_notices and not any(".lost." in n for n in append_notices)


def test_daily_maintenance_runs_steps_2_to_4_after_a_halt_and_exits_non_zero(tmp_path):
    """SEC-2026-12-03-halt-shrink-exit: a step-1 halt never skips the scan, the tests or the drift check."""
    import os
    import shutil
    import stat
    import subprocess

    repo = Path(__file__).resolve().parents[1]
    root = tmp_path / "agentteams"
    (root / "scripts").mkdir(parents=True)
    (root / "agentteams").mkdir()
    (root / "build_team.py").write_text("", encoding="utf-8")
    shutil.copy(repo / "scripts" / "run_daily_security_maintenance.sh", root / "scripts")
    bin_dir, log = tmp_path / "bin", tmp_path / "calls.log"
    bin_dir.mkdir()
    fake = (f"#!/bin/bash\necho \"$(basename \"$0\") $*\" >> {log}\n"
            "if [ \"$1\" = - ]; then cat >/dev/null; echo offline:fresh:0; exit 0; fi\n"
            "case \" $* \" in *\" --update \"*) exit \"${UPDATE_RC:-0}\";; esac\nexit 0\n")
    for name in ("python", "pytest"):
        (bin_dir / name).write_text(fake, encoding="utf-8")
        (bin_dir / name).chmod(stat.S_IRWXU)

    def run(update_rc: int) -> int:
        log.write_text("", encoding="utf-8")
        env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path), "UPDATE_RC": str(update_rc)}
        return subprocess.run(["bash", str(root / "scripts" / "run_daily_security_maintenance.sh")], env=env,
                              capture_output=True, text=True, timeout=60, check=False).returncode

    assert run(1) == 1
    calls = log.read_text(encoding="utf-8")
    assert "--scan-security" in calls and "pytest" in calls and "--check" in calls
    assert run(0) == 0   # control: no halt, clean exit
    assert os.path.exists(log)
