"""Per-section shrink overrides (--shrink-allow) and Codex native-body fencing / legacy retrofit.

Origin (2026-10-04 fleet update):
- ``--shrink-policy preserve`` pinned 20 researchteam fences (49 in musicmaker) because a
  template-RETIRED reference counts as "lost"; an operator now releases one named section at a
  time after reviewing it.
- A natively rendered Codex TOML carried its whole template body outside every fence, so
  ``--update --merge`` never refreshed it.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from agentteams import emit, shrink_allow
from agentteams.fences import _merge_fenced_content
from agentteams.frameworks import codex
from agentteams.frameworks.codex import CodexAdapter, _fence_native_body, retrofit_legacy_toml


# ---------------------------------------------------------------------------
# shrink_allow parsing
# ---------------------------------------------------------------------------


D = "0123456789ab"


def test_parse_entries_normalizes_and_rejects(monkeypatch):
    assert shrink_allow.parse_entries([f"./g.agent.md:content@{D}", " ", f"a/b.md:x_1@{D}"]) == {
        f"g.agent.md:content@{D}", f"a/b.md:x_1@{D}"}
    for bad in ("no-colon", "g.md:content", f"/abs.md:content@{D}", f"../../../up.md:content@{D}",
                f"a/../b.md:content@{D}", f"./a/./b.md:content@{D}", f"f.md:Bad-Id@{D}", f":content@{D}",
                "g.md:content@xyz"):
        with pytest.raises(shrink_allow.ShrinkAllowError):
            shrink_allow.parse_entries([bad])
    # Files agentteams itself renders above the agents dir, named as its own shrink report prints them.
    assert shrink_allow.parse_entries([f"../copilot-instructions.md:directory_structure@{D}",
                                       f"../../.goosehints:content@{D}"]) == {
        f"../copilot-instructions.md:directory_structure@{D}", f"../../.goosehints:content@{D}"}
    monkeypatch.setenv(shrink_allow.SHRINK_ALLOW_ENV, f"x.md:content@{D};y.md:protocols@{D}")
    assert shrink_allow.resolve([f"z.md:content@{D}"]) == {
        f"x.md:content@{D}", f"y.md:protocols@{D}", f"z.md:content@{D}"}


def test_a_grant_the_run_cannot_apply_is_skipped_not_fatal(monkeypatch, capsys):
    """OrthodoxLLM 2026-10-10: one unappliable entry failed the whole run (exit 2); now it is skipped with a warning."""
    monkeypatch.setenv(shrink_allow.SHRINK_ALLOW_ENV, f"/abs.md:content@{D};ok.md:content@{D}")
    assert shrink_allow.resolve(["not-an-entry"]) == {f"ok.md:content@{D}"}
    err = capsys.readouterr().err
    assert "/abs.md" in err and "not-an-entry" in err and "skipped" in err


# ---------------------------------------------------------------------------
# merge: preserve vs override
# ---------------------------------------------------------------------------

_DISK = ("<!-- AGENTTEAMS:BEGIN content v=1 -->\n# Agent\n\n- `references/retired-doc.md`\n"
         "- `references/live.md`\n<!-- AGENTTEAMS:END content -->\n\n## Project-Specific Notes\n\n"
         "my note\n")
_NEW = ("<!-- AGENTTEAMS:BEGIN content v=1 -->\n# Agent\n\n- `references/live.md`\n"
        "- `references/new.md`\n<!-- AGENTTEAMS:END content -->\n")


def test_preserve_pins_a_shrinking_section_by_default():
    mr = _merge_fenced_content(_NEW, _DISK, preserve_on_shrink=True, rel_path="agent.agent.md")
    assert "retired-doc.md" in mr.merged_content and "new.md" not in mr.merged_content
    assert mr.sections_preserved == ["content"] and not mr.shrink_overridden


def _entry(text: str = _DISK, path: str = "agent.agent.md") -> str:
    from agentteams.fences import _extract_fenced_regions

    return shrink_allow.key(path, "content", _extract_fenced_regions(text)["content"])


def test_override_applies_the_update_keeps_notes_and_records_the_lost_body():
    mr = _merge_fenced_content(_NEW, _DISK, preserve_on_shrink=True, rel_path="agent.agent.md",
                               shrink_allow=frozenset({_entry()}))
    assert "new.md" in mr.merged_content and "retired-doc.md" not in mr.merged_content
    assert "my note" in mr.merged_content                      # outside-fence text survives
    assert mr.shrink_overridden == ["content"]
    assert "retired-doc.md" in mr.lost_fence_bodies["content"]  # .lost sidecar material
    assert any("operator override" in n for n in mr.shrink_notices)


def test_override_for_another_file_fence_or_body_changes_nothing():
    good = _entry()
    stale_digest = good[:-12] + "000000000000"
    for allow in ({good.replace("agent.agent.md", "other.agent.md")},
                  {good.replace(":content@", ":protocols@")}, {stale_digest}):
        mr = _merge_fenced_content(_NEW, _DISK, preserve_on_shrink=True,
                                   rel_path="agent.agent.md", shrink_allow=frozenset(allow))
        assert "retired-doc.md" in mr.merged_content and not mr.shrink_overridden


def test_emit_all_applies_override_warns_unused_and_writes_sidecar(tmp_path, capsys):
    out, backup = tmp_path / "team", tmp_path / "bk"
    out.mkdir()
    (out / "agent.agent.md").write_text(_DISK, encoding="utf-8")
    typo = f"typo.agent.md:content@{D}"
    emit.emit_all([("agent.agent.md", _NEW)], output_dir=out, merge=True, yes=True,
                  backup_path=backup, shrink_allow=frozenset({_entry(), typo}))
    err = capsys.readouterr().err
    assert f"{typo}: released nothing" in err and f"{_entry()}: released nothing" not in err
    assert "shrink override active" in err
    assert "new.md" in (out / "agent.agent.md").read_text(encoding="utf-8")
    assert any("retired-doc.md" in p.read_text() for p in backup.rglob("*.lost.*"))


def test_override_refused_without_a_backup_dir(tmp_path, capsys):
    (tmp_path / "agent.agent.md").write_text(_DISK, encoding="utf-8")
    emit.emit_all([("agent.agent.md", _NEW)], output_dir=tmp_path, merge=True, yes=True,
                  backup_path=None, shrink_allow=frozenset({_entry()}))
    assert "refused" in capsys.readouterr().err
    assert "retired-doc.md" in (tmp_path / "agent.agent.md").read_text(encoding="utf-8")


_DISK2 = _DISK + ("\n<!-- AGENTTEAMS:BEGIN protocols v=1 -->\n- `references/old-proto.md`\n"
                  "<!-- AGENTTEAMS:END protocols -->\n")
_NEW2 = _NEW + "\n<!-- AGENTTEAMS:BEGIN protocols v=1 -->\n- `references/proto.md`\n<!-- AGENTTEAMS:END protocols -->\n"


@pytest.mark.parametrize("dry_run", [False, True])
def test_halt_honours_an_override_for_the_only_shrinking_section(tmp_path, dry_run):
    """2026-11-02: under halt the released section's own notice refused the file, so --shrink-allow never applied."""
    out, backup = tmp_path / "team", tmp_path / "bk"
    out.mkdir()
    (out / "agent.agent.md").write_text(_DISK, encoding="utf-8")
    result = emit.emit_all([("agent.agent.md", _NEW)], output_dir=out, merge=True, yes=True, dry_run=dry_run,
                           backup_path=backup, shrink_policy="halt", shrink_allow=frozenset({_entry()}))
    assert result.shrink_blocked == []
    assert any("operator override" in n for n in result.notices)
    assert ("new.md" in (out / "agent.agent.md").read_text(encoding="utf-8")) is not dry_run
    if not dry_run:
        assert any("retired-doc.md" in p.read_text() for p in backup.rglob("*.lost.*"))


@pytest.mark.parametrize("dry_run", [False, True])
def test_halt_still_refuses_a_file_with_another_unreleased_shrink(tmp_path, dry_run):
    out, backup = tmp_path / "team", tmp_path / "bk"
    out.mkdir()
    target = out / "agent.agent.md"
    target.write_text(_DISK2, encoding="utf-8")
    result = emit.emit_all([("agent.agent.md", _NEW2)], output_dir=out, merge=True, yes=True, dry_run=dry_run,
                           backup_path=backup, shrink_policy="halt", shrink_allow=frozenset({_entry(_DISK2)}))
    assert result.shrink_blocked == [str(target)]
    on_disk = target.read_text(encoding="utf-8")
    if dry_run:
        assert on_disk == _DISK2
    else:
        # F9-A per-fence hold-back: the unreleased `protocols` fence keeps its body while
        # the `--shrink-allow`-released `content` fence updates and writes its `.lost` sidecar.
        assert "old-proto.md" in on_disk
        assert "new.md" in on_disk and "retired-doc.md" not in on_disk
        assert list(backup.rglob("*.lost.content.*"))
        assert not list(backup.rglob("*.lost.protocols.*"))


def test_review_report_lists_pinned_sections_with_provenance(tmp_path, monkeypatch):
    out = tmp_path / "team"
    out.mkdir()
    (out / "agent.agent.md").write_text(_DISK, encoding="utf-8")
    report = tmp_path / "review" / "shrink.json"
    monkeypatch.setenv(shrink_allow.SHRINK_REPORT_ENV, str(report))
    emit.emit_all([("agent.agent.md", _NEW)], output_dir=out, merge=True, yes=True,
                  dry_run=True)
    import json

    items = json.loads(report.read_text())
    assert items[0]["entry"] == _entry() and "references/retired-doc.md" in items[0]["lost"]
    assert items[0]["provenance"]["references/retired-doc.md"] in {"never", "unknown"}
    assert report.with_suffix(".md").exists()


def _template_history_repo(root: Path) -> Path:
    """A throwaway git repo whose template history retires one token and keeps another.

    The test used to assert against agentteams' own history (a token retired in 703b1e2), which only held in a
    clone that had that commit; it now builds the history it checks.
    """
    import subprocess

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                       check=True, capture_output=True)

    root.mkdir(parents=True)

    tpl = root / "agentteams" / "templates" / "agent.template.md"
    tpl.parent.mkdir(parents=True)
    git("init", "-q")
    (root / "notes.md").write_text("references/only-in-notes.md\n")   # committed, but outside the templates dir
    tpl.write_text("See references/retired-doc.md and references/kept-doc.md.\n")
    git("add", "-A")
    git("commit", "-q", "-m", "add both")
    tpl.write_text("See references/kept-doc.md.\n")
    git("commit", "-q", "-am", "retire one")
    return root


def test_token_provenance_uses_template_history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # Isolate every git call (fixture and token_provenance) from the caller's repository and config: under a git hook,
    # GIT_DIR and friends would otherwise point the fixture's init/add/commit at the real repository.
    for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR",
                "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CEILING_DIRECTORIES"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    checkout = _template_history_repo(tmp_path / "repo")
    assert shrink_allow.token_provenance("references/retired-doc.md", checkout) == "retired"
    assert shrink_allow.token_provenance("references/kept-doc.md", checkout) == "current"
    assert shrink_allow.token_provenance("zz-never-in-any-template-zz", checkout) == "never"
    assert shrink_allow.token_provenance("references/retired-doc.md", None) == "unknown"
    # A token committed outside the templates directory does not count as template history.
    assert shrink_allow.token_provenance("references/only-in-notes.md", checkout) == "never"


# ---------------------------------------------------------------------------
# Codex: native body fenced; projected body untouched; legacy retrofit
# ---------------------------------------------------------------------------

_CANON = ("---\nname: Git Operations — X\ndescription: d\ntools: ['read', 'execute']\n---\n"
          "# Git Operations — X\n\nUse `references/github-workflows-merge.reference.md`.\n")


def _instructions(toml_text: str) -> str:
    return tomllib.loads(toml_text)["developer_instructions"]


def test_native_render_fences_the_body_and_adds_notes():
    di = _instructions(CodexAdapter().render_agent_file(_CANON, "git-operations", {}))
    assert di.count("AGENTTEAMS:BEGIN content") == 1
    assert di.index("AGENTTEAMS:END content") < di.index("## Project-Specific Notes") < di.index(
        "AGENTTEAMS:BEGIN codex_translation")
    assert codex.h1_count(di) == 1


def test_a_fenced_body_keeps_its_fences_and_gains_notes_once():
    """rc.12 (baseAgent at rc.11): a fenced body got no Notes region, so --overwrite refused to carry one."""
    body = "<!-- AGENTTEAMS:BEGIN invariant_core v=1 -->\nx\n<!-- AGENTTEAMS:END invariant_core -->"
    out = _fence_native_body(body)
    assert out.startswith(body) and out.count("## Project-Specific Notes") == 1
    assert _fence_native_body(out) == out                       # idempotent: a body with Notes is unchanged


def test_every_native_codex_agent_has_a_notes_region(tmp_path):
    """A full render: the orchestrator and governance agents come from section-fenced templates (rc.12)."""
    import build_team

    brief = Path(__file__).resolve().parents[1] / "examples" / "software-project" / "brief.json"
    out = tmp_path / ".codex" / "agents"
    (out / "references").mkdir(parents=True)
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # fresh intel: the gate refuses stale
    (out / "references" / "security-vulnerability-watch.json").write_text(
        f'{{"generated_at":"{now}","sources":[],"vulnerabilities":[],"osv_packages":[]}}', encoding="utf-8")
    assert build_team.main(["--description", str(brief), "--framework", "codex", "--output", str(out),
                            "--yes", "--no-scan", "--security-offline"]) == 0
    tomls = sorted(out.glob("*.toml"))
    assert len(tomls) >= 20, [t.name for t in tomls]
    for path in tomls:
        di = tomllib.loads(path.read_text(encoding="utf-8"))["developer_instructions"]
        assert di.count("## Project-Specific Notes") == 1, path.name
        assert di.index("## Project-Specific Notes") < di.index("AGENTTEAMS:BEGIN codex_translation"), path.name
    assert {"orchestrator.toml", "security.toml", "navigator.toml"} <= {t.name for t in tomls}


def test_retrofit_wraps_only_the_body():
    legacy = CodexAdapter().render_agent_file(_CANON, "git-operations", {})
    # Simulate a pre-fix file: strip the content fence and notes the fixed renderer now adds.
    old = legacy.replace("<!-- AGENTTEAMS:BEGIN content v=1 -->\n", "").replace(
        "<!-- AGENTTEAMS:END content -->\n", "")
    old = old[:old.index("\n## Project-Specific Notes")] + "\n\n" + old[old.index(
        "<!-- AGENTTEAMS:BEGIN codex_translation"):]
    out = retrofit_legacy_toml(old)
    assert out is not None and tomllib.loads(out)["name"] == "git-operations"
    di = _instructions(out)
    assert di.startswith("<!-- AGENTTEAMS:BEGIN content v=1 -->\n# Git Operations")
    assert di.count("AGENTTEAMS:BEGIN codex_translation") == 1
    assert retrofit_legacy_toml(out) is None          # idempotent: already fenced
    assert retrofit_legacy_toml('name = "x"\n') is None


def test_merge_refreshes_a_legacy_native_toml(tmp_path):
    """End to end through emit_all: an unfenced legacy body is retrofitted, then replaced."""
    adapter = CodexAdapter()
    stale_canon = _CANON.replace("Use `references/github-workflows-merge", "Use `references/git-procedures.md` and `references/github-workflows-merge")
    stale = adapter.render_agent_file(stale_canon, "git-operations", {})
    stale = stale.replace("<!-- AGENTTEAMS:BEGIN content v=1 -->\n", "").replace(
        "<!-- AGENTTEAMS:END content -->\n", "")
    stale = stale[:stale.index("\n## Project-Specific Notes")] + "\n\n" + stale[stale.index(
        "<!-- AGENTTEAMS:BEGIN codex_translation"):]
    target = tmp_path / "git-operations.toml"
    target.write_text(stale, encoding="utf-8")
    fresh = adapter.render_agent_file(_CANON, "git-operations", {})
    from agentteams.fences import _extract_fenced_regions

    retro = retrofit_legacy_toml(stale)
    entry = shrink_allow.key("git-operations.toml", "content",
                             _extract_fenced_regions(retro)["content"])
    result = emit.emit_all([("git-operations.toml", fresh)], output_dir=tmp_path, merge=True,
                           yes=True, auto_fence_legacy=True, backup_path=tmp_path / "bk",
                           shrink_allow=frozenset({entry}))
    assert result.fence_injected
    di = _instructions(target.read_text(encoding="utf-8"))
    assert "git-procedures.md" not in di and di.count("AGENTTEAMS:BEGIN content") == 1
    assert di.count("AGENTTEAMS:BEGIN codex_translation") == 1


def test_merge_keeps_hand_written_notes_in_a_fenced_toml(tmp_path):
    adapter = CodexAdapter()
    current = adapter.render_agent_file(_CANON, "git-operations", {})
    with_notes = current.replace("## Project-Specific Notes\n", "## Project-Specific Notes\n\n### Mine\nkeep me\n", 1)
    target = tmp_path / "git-operations.toml"
    target.write_text(with_notes, encoding="utf-8")
    newer = adapter.render_agent_file(_CANON.replace("Use `", "Always use `"), "git-operations", {})
    emit.emit_all([("git-operations.toml", newer)], output_dir=tmp_path, merge=True, yes=True)
    di = _instructions(target.read_text(encoding="utf-8"))
    assert "Always use" in di and "keep me" in di


def test_retrofit_keeps_hand_written_notes_outside_the_fence(tmp_path):
    """Adversarial B1: a legacy TOML with notes must not have them swallowed by the fence."""
    legacy = CodexAdapter().render_agent_file(_CANON, "git-operations", {})
    legacy = legacy.replace("<!-- AGENTTEAMS:BEGIN content v=1 -->\n", "").replace(
        "<!-- AGENTTEAMS:END content -->\n", "").replace(
        "## Project-Specific Notes\n", "## Project-Specific Notes\n\n### Ours\nkeep this\n", 1)
    out = retrofit_legacy_toml(legacy)
    di = _instructions(out)
    assert di.index("AGENTTEAMS:END content") < di.index("## Project-Specific Notes")
    assert "keep this" in di.split("AGENTTEAMS:END content")[1]
    target = tmp_path / "git-operations.toml"
    target.write_text(legacy, encoding="utf-8")
    newer = CodexAdapter().render_agent_file(_CANON.replace("Use `", "Always use `"),
                                             "git-operations", {})
    emit.emit_all([("git-operations.toml", newer)], output_dir=tmp_path, merge=True, yes=True,
                  auto_fence_legacy=True, backup_path=tmp_path / "bk")
    di = _instructions(target.read_text(encoding="utf-8"))
    assert "Always use" in di and "keep this" in di


def test_a_grant_for_a_file_above_the_agents_dir_releases_it(tmp_path):
    """The shrink report names ../copilot-instructions.md this way; the grant it prints must be applicable."""
    project, backup = tmp_path / "proj", tmp_path / "bk"
    out = project / ".github" / "agents"
    out.mkdir(parents=True)
    (project / ".github" / "copilot-instructions.md").write_text(_DISK, encoding="utf-8")
    entry = shrink_allow.parse_entries([_entry(path="../copilot-instructions.md")])
    emit.emit_all([("../copilot-instructions.md", _NEW)], output_dir=out, merge=True, yes=True,
                  backup_path=backup, shrink_allow=entry)
    text = (project / ".github" / "copilot-instructions.md").read_text(encoding="utf-8")
    assert "new.md" in text and "retired-doc.md" not in text and "my note" in text
    lost = list(backup.rglob("*.lost.*"))
    assert lost and all(p.resolve().is_relative_to(backup.resolve()) for p in lost)
