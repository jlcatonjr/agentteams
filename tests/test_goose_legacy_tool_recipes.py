"""Under --update --merge a legacy Goose tool recipe keeps its orchestrator entry while its file exists.

A brief tool is emitted as a document, never an agent, so ``_sub_recipe_exclusions`` drops every
``tool_agents`` slug. A Goose recipe has no fence, so before this a merge silently dropped the
orchestrator's delegation to a ``tool-<name>.yaml`` still on disk; it is now kept while the file exists.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import build_team
from agentteams.cli.render_pipeline import mark_legacy_tool_recipes
from agentteams.frameworks.goose import LEGACY_TOOL_RECIPES_KEY, GooseAdapter
from tests.test_goose_sub_recipes_merge import BRIEF, _env, _seed_offline_waiver  # noqa: F401

_ORCH = """\
---
name: Orchestrator
description: Routes work
handoffs:
  - label: Alpha
    agent: alpha
    prompt: do alpha work
---

# Orchestrator

Routes all work.
"""


def _paths(recipe: str) -> list[str]:
    return re.findall(r'path:\s*"\./([^"]+)\.yaml"', recipe)


def _manifest(**extra: object) -> dict:
    base: dict = {
        "project_name": "TestProject",
        "output_files": [{"path": "alpha.agent.md"}],
        "agent_slug_list": ["orchestrator", "alpha"],
        "existing_agent_slugs": ["alpha", "tool-pandoc"],
        "tool_agents": [{"slug": "tool-pandoc"}],
    }
    base.update(extra)
    return base


# --- adapter -----------------------------------------------------------------------------------


def test_without_the_key_the_tool_slug_stays_excluded() -> None:
    recipe = GooseAdapter().render_agent_file(_ORCH, "orchestrator", _manifest())
    assert "tool-pandoc" not in _paths(recipe)


def test_with_the_key_the_entry_is_present_once_with_a_legacy_notice(capsys: pytest.CaptureFixture[str]) -> None:
    manifest = _manifest(**{LEGACY_TOOL_RECIPES_KEY: ["tool-pandoc"]})
    recipe = GooseAdapter().render_agent_file(_ORCH, "orchestrator", manifest)
    assert _paths(recipe).count("tool-pandoc") == 1
    err = capsys.readouterr().err
    assert "tool-pandoc" in err and "legacy" in err and "--overwrite" in err


def test_a_second_render_does_not_duplicate_the_entry() -> None:
    manifest = _manifest(**{LEGACY_TOOL_RECIPES_KEY: ["tool-pandoc"]})
    first = GooseAdapter().render_agent_file(_ORCH, "orchestrator", manifest)
    second = GooseAdapter().render_agent_file(_ORCH, "orchestrator", manifest)
    assert first == second and _paths(second).count("tool-pandoc") == 1


def test_a_legacy_slug_not_on_disk_is_not_added() -> None:
    manifest = _manifest(existing_agent_slugs=["alpha"], **{LEGACY_TOOL_RECIPES_KEY: ["tool-pandoc"]})
    recipe = GooseAdapter().render_agent_file(_ORCH, "orchestrator", manifest)
    assert "tool-pandoc" not in _paths(recipe)


def test_only_tool_slugs_in_the_key_are_kept() -> None:
    manifest = _manifest(
        existing_agent_slugs=["alpha", "tool-pandoc", "tool-latex"],
        tool_agents=[{"slug": "tool-pandoc"}, {"slug": "tool-latex"}],
        **{LEGACY_TOOL_RECIPES_KEY: ["tool-pandoc"]},
    )
    paths = _paths(GooseAdapter().render_agent_file(_ORCH, "orchestrator", manifest))
    assert "tool-pandoc" in paths and "tool-latex" not in paths


# --- the CLI helper that sets the key ------------------------------------------------------------


def _recipes(tmp_path: Path, *, legacy: bool) -> Path:
    out = tmp_path / ".goose" / "recipes"
    out.mkdir(parents=True)
    if legacy:
        (out / "tool-pandoc.yaml").write_text('version: "1.0.0"\ntitle: "Pandoc"\n', encoding="utf-8")
    return out


def test_helper_sets_the_key_when_the_file_exists(tmp_path: Path) -> None:
    manifest = _manifest()
    out = _recipes(tmp_path, legacy=True)
    assert mark_legacy_tool_recipes(manifest, out, "goose", agent_ext=".yaml", overwrite=False) == ["tool-pandoc"]
    assert manifest[LEGACY_TOOL_RECIPES_KEY] == ["tool-pandoc"]


@pytest.mark.parametrize(("legacy", "overwrite", "framework"), [
    (False, False, "goose"),  # no file on disk
    (True, True, "goose"),  # --overwrite removes the file and the entry
    (True, False, "claude"),  # Goose only
])
def test_helper_leaves_the_key_unset(tmp_path: Path, legacy: bool, overwrite: bool, framework: str) -> None:
    manifest = _manifest(**{LEGACY_TOOL_RECIPES_KEY: ["stale"]})
    out = _recipes(tmp_path, legacy=legacy)
    ext = ".yaml" if framework == "goose" else ".md"
    assert mark_legacy_tool_recipes(manifest, out, framework, agent_ext=ext, overwrite=overwrite) == []
    assert LEGACY_TOOL_RECIPES_KEY not in manifest


def test_the_key_is_not_part_of_the_manifest_fingerprint() -> None:
    from agentteams.drift import compute_manifest_fingerprint

    assert compute_manifest_fingerprint(_manifest()) == compute_manifest_fingerprint(
        _manifest(**{LEGACY_TOOL_RECIPES_KEY: ["tool-pandoc"]}))


# --- end to end ---------------------------------------------------------------------------------


def _run(proj: Path, *flags: str) -> int:
    return build_team.main([
        "--description", str(BRIEF), "--project", str(proj), "--framework", "goose",
        *flags, "--yes", "--no-scan", "--security-offline",
    ])


def test_update_merge_keeps_the_legacy_entry_and_check_is_clean(
    tmp_path: Path, _env: None, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    if not BRIEF.is_file():
        pytest.skip("research-project brief not found")
    proj = tmp_path / "proj"
    proj.mkdir()
    recipes = proj / ".goose" / "recipes"
    _seed_offline_waiver(recipes)
    assert _run(proj) == 0
    orch = recipes / "orchestrator.yaml"
    assert "tool-pandoc" not in _paths(orch.read_text(encoding="utf-8"))
    (recipes / "tool-pandoc.yaml").write_text(
        'version: "1.0.0"\ntitle: "Pandoc"\ninstructions: |\n  legacy\n', encoding="utf-8")
    capsys.readouterr()

    assert _run(proj, "--update", "--merge") == 0
    err = capsys.readouterr().err
    assert _paths(orch.read_text(encoding="utf-8")).count("tool-pandoc") == 1
    assert err.count("legacy tool-agent recipe") == 1
    assert _run(proj, "--check") == 0
    assert "tool-pandoc" in _paths(orch.read_text(encoding="utf-8"))

    # Deleting the file retires the kept entry on the next update.
    (recipes / "tool-pandoc.yaml").unlink()
    assert _run(proj, "--update", "--merge") == 0
    assert "tool-pandoc" not in _paths(orch.read_text(encoding="utf-8"))


@pytest.mark.usefixtures("signing_preapproved")
def test_update_overwrite_removes_the_legacy_file_and_its_entry(
    tmp_path: Path, _env: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    """--overwrite (with a recorded clearance) retires the legacy recipe: file and entry both go.

    Asserts on the files before the exit code, so a non-zero exit from an unrelated end-of-run
    check (an enforcement-integrity pin, say) is reported after the behaviour under test.
    """
    if not BRIEF.is_file():
        pytest.skip("research-project brief not found")
    from tests.test_update_backup_manifest import _seed_pass

    proj = tmp_path / "proj"
    proj.mkdir()
    recipes = proj / ".goose" / "recipes"
    _seed_offline_waiver(recipes)
    assert _run(proj) == 0
    orch = recipes / "orchestrator.yaml"
    legacy = recipes / "tool-pandoc.yaml"
    legacy.write_text('version: "1.0.0"\ntitle: "Pandoc"\ninstructions: |\n  legacy\n', encoding="utf-8")
    assert _run(proj, "--update", "--merge") == 0
    assert "tool-pandoc" in _paths(orch.read_text(encoding="utf-8"))
    capsys.readouterr()

    _seed_pass(recipes, monkeypatch)
    rc = _run(proj, "--update", "--overwrite")
    out = capsys.readouterr()
    assert not legacy.exists(), f"legacy recipe not removed (rc={rc}): {out.err[-2000:]}"
    assert "tool-pandoc" not in _paths(orch.read_text(encoding="utf-8"))
    assert "keeps sub_recipe 'tool-pandoc'" not in out.err
    assert rc == 0, out.err[-2000:]
