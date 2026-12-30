"""Root AGENTS.md short forms: the dev-merge stub, handle-only roster, and the dropped template comment."""

from __future__ import annotations

from pathlib import Path

import pytest

import build_team
from agentteams import analyze, ingest, render
from agentteams.cli import dev_merge
from agentteams.cli.output_target import apply_adapter_guard
from agentteams.fences import _extract_fenced_regions, _merge_fenced_content
from agentteams.frameworks import _agents_md_slim as slim
from agentteams.frameworks.registry import FRAMEWORKS
from agentteams.frameworks.structural_merge import post_merge_structural
from agentteams.interop import export_to_cai, import_from_cai
from tests.test_goose_sub_recipes_merge import _env, _seed_offline_waiver  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "agentteams" / "templates" / "copilot-instructions.template.md"
BRIEF = ROOT / "examples" / "research-project" / "brief.json"
OWNERS = {"goose": ".goose/recipes", "codex": ".codex/agents", "grok": ".grok/agents", "agents-md": ".agents"}


def _full(framework: str) -> str:
    manifest = analyze.build_manifest(ingest.load(BRIEF, scan_project=False), framework=framework)
    text = render.resolve_placeholders(TEMPLATE.read_text(encoding="utf-8"), manifest["auto_resolved_placeholders"])
    return FRAMEWORKS[framework]().render_instructions_file(text, manifest)


def _emit(framework: str, root: Path) -> str:
    out = root / OWNERS[framework]
    out.mkdir(parents=True, exist_ok=True)
    adapter = FRAMEWORKS[framework]()
    rel = adapter.finalize_output_path("../copilot-instructions.md", "instructions")
    return dict(apply_adapter_guard(adapter, slim.slim_rendered_agents_md([(rel, _full(framework))], out), out))[rel]


def _sign(root: Path) -> None:
    path = root / slim.DEV_MERGE_AUTH_REL
    path.parent.mkdir(parents=True)
    path.write_text("not a valid authorization", encoding="utf-8")


def test_the_path_is_the_one_merge_pr_reads() -> None:
    assert slim.DEV_MERGE_AUTH_REL == dev_merge.AUTH_FILE_REL


@pytest.mark.parametrize("framework", sorted(OWNERS))
def test_only_the_two_sections_change(framework: str, tmp_path: Path) -> None:
    full, out = _extract_fenced_regions(_full(framework)), _extract_fenced_regions(_emit(framework, tmp_path))
    assert list(full) == list(out)
    assert {sid for sid in full if full[sid] != out[sid]} == {"dev_merge_rule", "managed_merge_rule", "agent_team"}


@pytest.mark.parametrize("framework", sorted(OWNERS))
def test_a_present_file_keeps_the_full_rule_even_when_invalid(framework: str, tmp_path: Path) -> None:
    _sign(tmp_path)
    key = "dev_merge_rule"
    assert _extract_fenced_regions(_emit(framework, tmp_path))[key] == _extract_fenced_regions(_full(framework))[key]


def test_a_dangling_link_counts_as_present(tmp_path: Path) -> None:
    (tmp_path / ".agentteams").mkdir()
    (tmp_path / slim.DEV_MERGE_AUTH_REL).symlink_to(tmp_path / "gone")
    assert slim.DEV_MERGE_STUB_BODY not in slim.slim_agents_md(_full("goose"), tmp_path)


def test_the_stub_grants_nothing() -> None:
    body = slim.DEV_MERGE_STUB_BODY
    assert "Not in force" in body and "authorizes\nno merge" in body
    assert "--merge-pr" not in body and "may merge" not in body


@pytest.mark.parametrize("stray", [" <!-- AGENTTEAMS:BEGIN dev_merge_rule v=1 -->",
                                   "\n<!-- AGENTTEAMS:BEGIN dev_merge_rule v=1 -->\n",
                                   "\n<!-- AGENTTEAMS:BEGIN agent_team v=1 -->\n"])
def test_a_stray_marker_never_deletes_governance_text(stray: str, tmp_path: Path) -> None:
    """Security F1: from a brief value, or from a converted or imported file, the text is left as it was."""
    manifest = analyze.build_manifest(ingest.load(BRIEF, scan_project=False), framework="goose")
    manifest["auto_resolved_placeholders"]["REFERENCE_DB_PATH"] = "refs/x.bib" + stray
    text = render.resolve_placeholders(TEMPLATE.read_text(encoding="utf-8"), manifest["auto_resolved_placeholders"])
    rendered = FRAMEWORKS["goose"]().render_instructions_file(text, manifest)
    assert slim.slim_agents_md(rendered, tmp_path) == rendered
    imported = "# Team\n" + stray + "\n" + _full("goose")
    assert slim.slim_agents_md(imported, tmp_path) == imported


def test_the_short_form_keeps_the_fence_version() -> None:
    newer = slim.template_dev_merge_block().replace("dev_merge_rule v=1", "dev_merge_rule v=2")
    assert slim.short_fence("dev_merge_rule", newer).startswith("<!-- AGENTTEAMS:BEGIN dev_merge_rule v=2 -->\n")


def test_the_roster_keeps_every_handle_and_the_orchestrator_line(tmp_path: Path) -> None:
    import re

    full, out = (_extract_fenced_regions(t)["agent_team"] for t in (_full("goose"), _emit("goose", tmp_path)))
    assert re.findall(r"`@[\w-]+`", full) == re.findall(r"`@[\w-]+`", out)
    assert "entry point for all user requests" in out


def test_merging_swaps_both_ways_without_shrink_allow(tmp_path: Path) -> None:
    """The stub replaces a deployed full rule, and signing later brings the full rule back."""
    full, short = _full("goose"), _emit("goose", tmp_path)
    to_short = _merge_fenced_content(short, full, preserve_on_shrink=True).merged_content
    assert slim.DEV_MERGE_STUB_BODY in to_short
    back = _merge_fenced_content(full, to_short, preserve_on_shrink=True).merged_content
    assert _extract_fenced_regions(back)["dev_merge_rule"] == _extract_fenced_regions(full)["dev_merge_rule"]


def test_an_edited_roster_survives(tmp_path: Path) -> None:
    edited = _full("goose").replace("project structure and file location", "ask `docs/map.md` first")
    merged = _merge_fenced_content(_emit("goose", tmp_path), edited, preserve_on_shrink=True).merged_content
    assert "ask `docs/map.md` first" in merged


def test_the_old_template_comment_is_dropped_and_lookalikes_are_not(tmp_path: Path) -> None:
    comment = slim.TEMPLATE_MANIFEST_RE.search(TEMPLATE.read_text(encoding="utf-8")).group(0)
    fresh = _emit("goose", tmp_path)
    assert "SECTION MANIFEST" not in fresh
    merged, _ = post_merge_structural("../../AGENTS.md", fresh, "# Mine\n\n" + comment + "## Keep\n")
    assert "SECTION MANIFEST" not in merged and merged.startswith("# Mine\n\n## Keep\n")
    own = "# Mine\n\n<!--\nSECTION MANIFEST — my notes\n| a |\n-->\n"
    assert post_merge_structural("../../AGENTS.md", fresh, own)[0].startswith(own)


@pytest.mark.parametrize("framework", ["goose", "codex", "grok"])
def test_a_sync_projection_gets_the_short_forms(framework: str, tmp_path: Path) -> None:
    source = _full("goose").split("-->\n", 1)[1]
    cai = {"schema_version": "1.0", "source_framework": "claude", "agents": [],
           "instructions_binding": {"content": source}}
    out = tmp_path / OWNERS[framework]
    for _ in range(2):  # a second sync must not grow it back
        import_from_cai(cai, framework, out, preserve_existing=True)
        text = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
        assert slim.DEV_MERGE_STUB_BODY in text and "- `@navigator`\n" in text


def test_a_goose_pin_does_not_shorten_the_hub(tmp_path: Path) -> None:
    full, short = _full("goose"), _emit("goose", tmp_path)
    text, notices = slim.restore_roster_descriptions(slim.expand_dev_merge_stub(short), full)
    assert _extract_fenced_regions(text) == _extract_fenced_regions(full)
    assert len(notices) == 1 and "descriptions are the hub's own" in notices[0]


def test_a_new_agent_does_not_cost_the_others_their_descriptions(tmp_path: Path) -> None:
    short = _emit("goose", tmp_path).replace("- `@navigator`\n", "- `@navigator`\n- `@brand-new`\n")
    roster = _extract_fenced_regions(slim.restore_roster_descriptions(short, _full("goose"))[0])["agent_team"]
    assert "- `@brand-new`\n" in roster and "`@navigator` — project structure" in roster


def test_export_restores_the_templates_rule_never_an_edited_one(tmp_path: Path) -> None:
    """Security F2: the notice never vouches for somebody's edited copy."""
    _emit_to_disk = tmp_path / "AGENTS.md"
    _emit_to_disk.write_text(_emit("goose", tmp_path), encoding="utf-8")
    cai = export_to_cai(tmp_path / OWNERS["goose"], "goose")
    rule = _extract_fenced_regions(cai["instructions_binding"]["content"])["dev_merge_rule"]
    assert rule.strip() == slim.template_dev_merge_block().strip()
    edited = rule.replace("may merge a pull request", "may always merge a pull request")
    assert edited != rule
    assert not slim.is_short_form_of("dev_merge_rule", slim.short_fence("dev_merge_rule", rule), edited)


def test_an_imported_notice_is_corrected_where_the_file_exists(tmp_path: Path) -> None:
    short = _emit("goose", tmp_path / "a")
    _sign(tmp_path)
    assert slim.DEV_MERGE_STUB_BODY not in slim.slim_agents_md(short, tmp_path)


@pytest.mark.parametrize("framework", [*sorted(OWNERS), "antigravity"])
def test_a_clean_build_passes_check_and_a_second_update_changes_nothing(
    framework: str, tmp_path: Path, _env: None,  # noqa: F811
) -> None:
    """The comparison must see the text that was written, or every clean team reads as drifted."""
    _seed_offline_waiver(FRAMEWORKS[framework]().get_agents_dir(tmp_path))

    def run(*flags: str) -> int:
        return build_team.main(["--description", str(BRIEF), "--project", str(tmp_path), "--framework", framework,
                                *flags, "--yes", "--no-scan", "--security-offline"])

    assert run() == 0
    agents_md = tmp_path / "AGENTS.md"
    before = agents_md.read_text(encoding="utf-8")
    assert slim.DEV_MERGE_STUB_BODY in before
    assert run("--check") == 0
    assert run("--update", "--merge") == 0
    assert agents_md.read_text(encoding="utf-8") == before
