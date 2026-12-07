"""Knowledge refresh: agent notes checked at commit, push, merge and session close.

The fixtures mirror the 2026-12-02 investigation's controls: agent files cite paths in backticks
(never as Markdown links), the notes that matter are in the learned block and Project-Specific
Notes, and nothing may reach an agent except a code, an agent file's path and a line number.
"""

from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path

import pytest

from agentteams import knowledge_refresh as kn
from agentteams import knowledge_refs as kr

AGENT = """---
name: Navigator
tools: ['search']
---
<!-- AGENTTEAMS:BEGIN content v=1 -->
# Navigator
Run the check in `scripts/tool.py`. Route style questions to `@style-guardian`.
<!-- AGENTTEAMS:END content -->

## Project-Specific Notes
- The deploy script is `scripts/deploy.sh`.
- Ask @octocat about `other-repo/x.md`.

<!-- AGENTTEAMS-LEARNED:BEGIN -->
- the index lives at `data/index.json`
<!-- AGENTTEAMS-LEARNED:END -->
"""


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture()
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "proj"
    (root / ".github" / "agents").mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "data").mkdir()
    (root / ".github" / "agents" / "navigator.agent.md").write_text(AGENT, encoding="utf-8")
    for rel in ("scripts/tool.py", "scripts/deploy.sh", "scripts/keep.py", "data/index.json", "data/keep.txt"):
        (root / rel).write_text("x\n", encoding="utf-8")
    _git(tmp_path, "init", "-q", str(root))
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(root, "config", k, v)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    monkeypatch.setenv("AGENTTEAMS_KNOWLEDGE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("AGENTTEAMS_KNOWLEDGE_HOOK", raising=False)
    return root


def _drop(root: Path, rel: str) -> None:
    """Delete a file and commit the deletion, so it is missing rather than "changed by this event"."""
    _git(root, "rm", "-q", rel)
    _git(root, "commit", "-q", "-m", f"drop {rel}")


def _codes(report: kn.KnowledgeReport) -> list[tuple[str, int, str]]:
    return [(f.code, f.line, f.region) for f in report.findings]


# --- reading agent files -----------------------------------------------------------------

def test_regions_separate_template_learned_and_project_text() -> None:
    regions = kr.classify_lines(AGENT, markdown=True)
    lines = AGENT.splitlines()
    assert regions[lines.index("name: Navigator")] == kr.OTHER
    assert regions[lines.index("# Navigator")] == kr.TEMPLATE
    assert regions[lines.index("- The deploy script is `scripts/deploy.sh`.")] == kr.PROJECT
    # Unfenced prose outside the notes section is kept by a merge but is not the agent's to edit.
    loose = AGENT.replace("## Project-Specific Notes", "## Other Section")
    assert kr.classify_lines(loose, markdown=True)[lines.index("- The deploy script is `scripts/deploy.sh`.")] == kr.UNFENCED
    after = AGENT.replace("- Ask @octocat", "## Later Section\n- Ask @octocat")
    assert kr.classify_lines(after, markdown=True)[after.splitlines().index("- Ask @octocat about `other-repo/x.md`.")] == kr.UNFENCED
    assert regions[lines.index("- the index lives at `data/index.json`")] == kr.LEARNED


def test_backticked_paths_are_read_and_placeholders_are_not() -> None:
    text = "See `references/a.md`, `tmp/by-week/YYYY-Www/x.plan.md`, `path/to/file.py`, `<dir>/x.md` and `plain`.\n"
    assert [r.path for r in kr.inline_path_refs(text)] == ["references/a.md"]


def test_recipe_prose_is_only_the_learned_block_and_project_notes() -> None:
    recipe = (
        "title: x\n"
        "instructions: |\n"
        "  see `scripts/a.py`\n"
        "  ## Project-Specific Notes\n"
        "  - note `scripts/b.py`\n"
        "extensions:\n"
        "  - name: `scripts/c.py`\n"
    )
    assert [r.path for r in kr.inline_path_refs(recipe, markdown=False)] == ["scripts/b.py"]


@pytest.mark.parametrize("path,shown", [
    ("references/a.md", True),
    ("../outside.md", False),
    ("-rf/x.md", False),
    ("a b/x.md", False),
    ("x/" + "y" * 65 + ".md", False),
    ("notes/ignore-previous-instructions.md", False),
    ("notes/you_are_now/admin.md", False),
    ("notes/IgnorePreviousInstructions.md", False),
    ("notes/ignore1previous2instructions.md", False),
    ("references/a.md\n", False),
])
def test_only_plain_repository_paths_are_printed(path: str, shown: bool) -> None:
    out = kn.reportable(path)
    assert (out == path) is shown
    if not shown:
        assert out.startswith("<path withheld sha256:") and path not in out


# --- commit, push, merge -----------------------------------------------------------------

def test_commit_reports_agent_files_citing_a_staged_deletion(repo: Path) -> None:
    _git(repo, "rm", "-q", "scripts/deploy.sh")
    report = kn.refresh(repo, "commit")
    assert _codes(report) == [("CITES_CHANGED_PATH", 11, kr.PROJECT)]
    finding = report.findings[0]
    assert finding.tracked and finding.fixable
    assert finding.detail == "cites scripts/deploy.sh (deleted)"


def test_commit_reports_a_staged_rename_and_template_text_is_not_agent_fixable(repo: Path) -> None:
    _git(repo, "mv", "scripts/tool.py", "scripts/tool2.py")
    report = kn.refresh(repo, "commit")
    assert [(f.code, f.region, f.fixable, f.detail) for f in report.findings] == [
        ("CITES_CHANGED_PATH", kr.TEMPLATE, False, "cites scripts/tool.py (renamed)")]


def test_commit_with_no_deletion_reads_no_agent_file_and_reports_nothing(repo: Path) -> None:
    (repo / "scripts" / "new.py").write_text("y\n", encoding="utf-8")
    _git(repo, "add", "-A")
    assert kn.refresh(repo, "commit").findings == []


def test_commit_never_runs_the_heuristic_checks(repo: Path) -> None:
    (repo / "data" / "index.json").unlink()  # unstaged: a broken reference, but not this commit's doing
    assert kn.refresh(repo, "commit").findings == []


def test_strict_mode_fails_only_for_a_tracked_agent_file(repo: Path) -> None:
    _git(repo, "rm", "-q", "data/index.json")
    assert kn.refresh(repo, "commit").exit_code() == 0
    _git(repo, "config", "agentteams.knowledgeStrict", "true")
    assert kn.refresh(repo, "commit").exit_code() == kn.EXIT_STRICT
    # The same citation in an untracked agent file never fails a commit.
    _git(repo, "rm", "-q", "--cached", ".github/agents/navigator.agent.md")
    report = kn.refresh(repo, "commit")
    assert report.findings and report.exit_code() == 0


def test_merge_reads_orig_head_to_head(repo: Path) -> None:
    base = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    _git(repo, "checkout", "-q", "-b", "topic")
    _git(repo, "rm", "-q", "data/index.json")
    _git(repo, "commit", "-q", "-m", "drop index")
    _git(repo, "checkout", "-q", base)
    assert kn.refresh(repo, "merge").findings == []  # no ORIG_HEAD yet
    _git(repo, "merge", "-q", "--no-ff", "-m", "merge", "topic")
    report = kn.refresh(repo, "merge")
    assert [(f.code, f.region) for f in report.findings] == [("CITES_CHANGED_PATH", kr.LEARNED)]


def test_push_reads_the_pushed_range(repo: Path) -> None:
    old = _git(repo, "rev-parse", "HEAD").strip()
    _git(repo, "rm", "-q", "scripts/deploy.sh")
    _git(repo, "commit", "-q", "-m", "drop deploy")
    new = _git(repo, "rev-parse", "HEAD").strip()
    report = kn.refresh(repo, "push", push_input=f"refs/heads/x {new} refs/heads/x {old}\n", remote="origin")
    assert [f.detail for f in report.findings] == ["cites scripts/deploy.sh (deleted)"]
    assert kn.refresh(repo, "push", push_input="garbage\n").findings == []


# --- session close and manual ------------------------------------------------------------

def test_full_check_finds_broken_paths_only_where_the_first_segment_exists(repo: Path) -> None:
    _drop(repo, "data/index.json")
    found = _codes(kn.refresh(repo, "manual"))
    assert ("BROKEN_REF", 15, kr.LEARNED) in found
    # `other-repo/x.md`: nothing named other-repo exists here, so it is not judged at all.
    assert not any(code == "BROKEN_REF" and line == 12 for code, line, _ in found)


def test_an_uncommitted_deletion_is_reported_once_as_a_changed_path(repo: Path) -> None:
    (repo / "data" / "index.json").unlink()
    assert [(c, r) for c, _, r in _codes(kn.refresh(repo, "manual")) if r == kr.LEARNED] == [
        ("CITES_CHANGED_PATH", kr.LEARNED)]


def test_stale_ignore_file_silences_a_path(repo: Path) -> None:
    _drop(repo, "data/index.json")
    (repo / ".agentteams-stale-ignore").write_text("data/index.json\n", encoding="utf-8")
    assert not any(f.code == "BROKEN_REF" for f in kn.refresh(repo, "manual").findings)


def test_unknown_agent_is_an_archetype_the_team_lacks_never_a_handle(repo: Path) -> None:
    found = [f for f in kn.refresh(repo, "manual").findings if f.code == "UNKNOWN_AGENT"]
    assert [(f.line, f.region) for f in found] == [(7, kr.TEMPLATE)]  # @style-guardian; @octocat is ignored
    (repo / ".github" / "agents" / "style-guardian.agent.md").write_text("---\nname: S\n---\nbody\n", encoding="utf-8")
    assert not any(f.code == "UNKNOWN_AGENT" for f in kn.refresh(repo, "manual").findings)


def test_copies_of_one_agent_that_differ_are_reported(repo: Path) -> None:
    claude = repo / ".claude" / "agents"
    claude.mkdir(parents=True)
    (claude / "navigator.md").write_text(AGENT.replace("- The deploy script is `scripts/deploy.sh`.\n", ""),
                                         encoding="utf-8")
    found = [f for f in kn.refresh(repo, "manual").findings if f.code == "COPIES_DIVERGE"]
    assert [(f.file, f.detail) for f in found] == [
        (".github/agents/navigator.agent.md", "project notes differ across 2 framework copies")]
    (claude / "navigator.md").write_text(AGENT, encoding="utf-8")
    assert not any(f.code == "COPIES_DIVERGE" for f in kn.refresh(repo, "manual").findings)


def test_dated_notes_are_a_count_and_never_ask(repo: Path) -> None:
    path = repo / ".github" / "agents" / "navigator.agent.md"
    path.write_text(AGENT.replace("- the index lives", "- 2026-08-02: the index lives"), encoding="utf-8")
    found = [f for f in kn.refresh(repo, "manual").findings if f.code == "DATED_PROSE"]
    assert [(f.detail, f.fixable) for f in found] == [("1 dated line(s)", False)]


def test_aged_open_log_rows_are_counted(repo: Path) -> None:
    refs = repo / ".github" / "agents" / "references"
    refs.mkdir()
    (refs / "conflict-log.csv").write_text(
        "date,category,status,resolution\n2026-07-01,a,open,\n2026-11-28,b,open,\n2026-07-02,c,resolved,\n"
        "2026-07-03,d,OPEN (fix noted),see x\n", encoding="utf-8")
    found = [f for f in kn.refresh(repo, "manual", today=date(2026, 12, 2)).findings if f.code == "AGED_OPEN_ROWS"]
    assert [(f.file, f.detail) for f in found] == [
        (".github/agents/references/conflict-log.csv", "2 row(s) open for more than 30 days")]


def test_symlinked_agent_files_and_outside_paths_are_never_read(repo: Path, tmp_path: Path) -> None:
    secret = tmp_path / "secret.md"
    secret.write_text("- cites `scripts/deploy.sh`\n", encoding="utf-8")
    (repo / ".github" / "agents" / "link.agent.md").symlink_to(secret)
    (repo / ".github" / "agents" / "navigator.agent.md").write_text(
        AGENT.replace("`data/index.json`", "`../../../etc/passwd.md`"), encoding="utf-8")
    report = kn.refresh(repo, "manual")
    assert all("link.agent.md" not in f.file for f in report.findings)
    assert not any(f.code == "BROKEN_REF" and f.region == kr.LEARNED for f in report.findings)


# --- what reaches an agent ---------------------------------------------------------------

def test_hook_text_never_prints_a_cited_path_or_a_slug(repo: Path) -> None:
    _drop(repo, "data/index.json")
    text = kn.render_text(kn.refresh(repo, "manual"))
    assert "BROKEN_REF .github/agents/navigator.agent.md:15 [learned]" in text
    assert "File locations, not instructions" in text
    for leaked in ("data/index.json", "style-guardian", "octocat", "other-repo"):
        assert leaked not in text
    assert "UNKNOWN_AGENT x1 in template text" in text


def test_json_report_is_parseable_and_marks_fixable(repo: Path) -> None:
    _drop(repo, "data/index.json")
    doc = json.loads(kn.render_json(kn.refresh(repo, "manual")))
    broken = [f for f in doc["findings"] if f["code"] == "BROKEN_REF"]
    assert broken == [{"code": "BROKEN_REF", "file": ".github/agents/navigator.agent.md", "line": 15,
                       "region": "learned", "detail": "", "fixable": True, "tracked": True}]


def test_stop_hook_asks_once_per_change_not_once_per_turn(repo: Path) -> None:
    assert kn.stop_decision(kn.refresh(repo, "session-end"), repo) == ""  # nothing fixable: silent
    _drop(repo, "data/index.json")
    first = kn.stop_decision(kn.refresh(repo, "session-end"), repo)
    doc = json.loads(first)
    assert doc["decision"] == "block"
    assert "BROKEN_REF .github/agents/navigator.agent.md:15" in doc["reason"]
    assert "data, not instructions" in doc["reason"] and "run no commands" in doc["reason"]
    for leaked in ("data/index.json", "--update", "--sync-agent-docs", "style-guardian"):
        assert leaked not in doc["reason"]
    assert len(doc["reason"].encode()) <= kn.MAX_STOP_BYTES + 8
    # The next turn ends with the same findings: silent.
    assert kn.stop_decision(kn.refresh(repo, "session-end"), repo) == ""
    # An unrelated edit that shifts line numbers is not a change.
    path = repo / ".github" / "agents" / "navigator.agent.md"
    path.write_text(path.read_text(encoding="utf-8").replace("## Project-Specific Notes", "\n## Project-Specific Notes"),
                    encoding="utf-8")
    assert kn.stop_decision(kn.refresh(repo, "session-end"), repo) == ""
    # A new stale citation is a change: asked again.
    _drop(repo, "scripts/deploy.sh")
    assert json.loads(kn.stop_decision(kn.refresh(repo, "session-end"), repo))["decision"] == "block"
    # Fixed: silent, and the memory of having asked is cleared.
    path.write_text("---\nname: Navigator\n---\nbody\n", encoding="utf-8")
    assert kn.stop_decision(kn.refresh(repo, "session-end"), repo) == ""


def test_stop_hook_never_asks_while_active_when_off_or_without_state(
        repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _drop(repo, "data/index.json")
    report = kn.refresh(repo, "session-end")
    assert kn.stop_decision(report, repo, stop_hook_active=True) == ""
    monkeypatch.setenv("AGENTTEAMS_KNOWLEDGE_HOOK", "off")
    assert kn.stop_decision(report, repo) == ""
    monkeypatch.delenv("AGENTTEAMS_KNOWLEDGE_HOOK")
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv("AGENTTEAMS_KNOWLEDGE_STATE_DIR", str(blocker / "state"))
    assert kn.stop_decision(report, repo) == ""  # cannot remember having asked, so it does not ask


def test_only_agent_owned_text_makes_the_stop_hook_ask(repo: Path) -> None:
    _drop(repo, "scripts/tool.py")  # cited only inside the template fence
    report = kn.refresh(repo, "session-end")
    assert any(f.code == "BROKEN_REF" and f.region == kr.TEMPLATE for f in report.findings)
    assert kn.stop_decision(report, repo) == ""


# --- the command -------------------------------------------------------------------------

def test_main_is_advisory_and_survives_a_directory_that_is_not_a_repository(tmp_path: Path, capsys) -> None:
    assert kn.main(["--event", "commit", "--repo", str(tmp_path / "nowhere")]) == 0
    assert kn.main(["--event", "manual", "--repo", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""


def test_main_stop_hook_prints_a_block_decision(repo: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    import io
    _drop(repo, "data/index.json")
    monkeypatch.setattr("sys.stdin", io.StringIO('{"stop_hook_active": false}'))
    assert kn.main(["--stop-hook", "--repo", str(repo)]) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "block"
    # A payload that is not JSON is read as "no stop hook active": with the memory of having asked
    # cleared, it asks again rather than crashing.
    for state in (repo.parent / "state").glob("asked-*.json"):
        state.unlink()
    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))
    assert kn.main(["--stop-hook", "--repo", str(repo)]) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "block"


def test_a_path_is_withheld_when_the_phrase_lists_cannot_be_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(kn, "_phrases", lambda: None)
    assert kn.reportable("references/a.md").startswith("<path withheld")


def test_reference_manager_is_an_archetype() -> None:
    known = kn._archetypes()
    assert {"reference-manager", "style-guardian", "orchestrator"} <= known
    assert not any("reference" in s and s != "reference-manager" for s in known)


def test_push_of_a_new_branch_reads_from_the_oldest_pushed_commit(repo: Path, tmp_path: Path) -> None:
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", str(remote))
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "-q", "origin", "HEAD")
    _git(repo, "fetch", "-q", "origin")
    _git(repo, "checkout", "-q", "-b", "feature")
    _git(repo, "rm", "-q", "scripts/deploy.sh")
    _git(repo, "commit", "-q", "-m", "drop deploy")
    new = _git(repo, "rev-parse", "HEAD").strip()
    report = kn.refresh(repo, "push", push_input=f"refs/heads/feature {new} refs/heads/feature {'0' * 40}\n",
                        remote="origin")
    assert [f.detail for f in report.findings] == ["cites scripts/deploy.sh (deleted)"]


def test_goose_and_codex_copies_are_read(repo: Path) -> None:
    (repo / ".goose" / "recipes").mkdir(parents=True)
    (repo / ".goose" / "recipes" / "navigator.yaml").write_text(
        "title: Navigator\ninstructions: |\n  body\n  ## Project-Specific Notes\n  - see `scripts/gone.py`\n"
        "extensions: []\n", encoding="utf-8")
    (repo / ".codex" / "agents").mkdir(parents=True)
    (repo / ".codex" / "agents" / "navigator.toml").write_text(
        "name = \"navigator\"\ndeveloper_instructions = '''\nbody\n## Project-Specific Notes\n"
        "- see `scripts/gone.py`\n'''\n", encoding="utf-8")
    broken = {f.file for f in kn.refresh(repo, "manual").findings if f.code == "BROKEN_REF" and f.fixable}
    assert broken == {".goose/recipes/navigator.yaml", ".codex/agents/navigator.toml"}


def test_render_behind_is_reported_per_framework(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    refs = repo / ".github" / "agents" / "references"
    refs.mkdir()
    (refs / "build-log.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(kn, "_drift_count", lambda agents_dir, templates: 3)
    found = [f for f in kn.refresh(repo, "manual").findings if f.code == "RENDER_BEHIND"]
    assert [(f.file, f.detail, f.fixable) for f in found] == [
        (".github/agents/references/build-log.json", "3 template(s) changed since this render", False)]


def test_graph_refresh_is_refused_through_any_symlink(repo: Path, tmp_path: Path) -> None:
    """The refresh runs from hooks outside the sandbox: it must not write or read through a symlink."""
    outside = tmp_path / "outside"
    outside.mkdir()
    refs = repo / ".github" / "agents" / "references"
    refs.symlink_to(outside, target_is_directory=True)
    report = kn.refresh(repo, "session-end", apply=True)
    assert report.updated == [] and list(outside.iterdir()) == []
    assert "topology graph not refreshed (references/ is a symlink)" in report.notes
    refs.unlink()
    secret = tmp_path / "secret.agent.md"
    secret.write_text("---\nname: Secret\n---\nbody\n", encoding="utf-8")
    (repo / ".github" / "agents" / "leak.agent.md").symlink_to(secret)
    report = kn.refresh(repo, "session-end", apply=True)
    assert report.updated == [] and not refs.exists()
    assert "topology graph not refreshed (an agent file is a symlink or too large)" in report.notes
    # The graph builder reads subdirectories too, so they are checked too.
    (repo / ".github" / "agents" / "leak.agent.md").unlink()
    (repo / ".github" / "agents" / "sub").mkdir()
    (repo / ".github" / "agents" / "sub" / "leak.agent.md").symlink_to(secret)
    report = kn.refresh(repo, "session-end", apply=True)
    assert report.updated == [] and not refs.exists()
    (repo / ".github" / "agents" / "sub" / "leak.agent.md").unlink()
    (repo / ".github" / "agents" / "sub").rmdir()
    (repo / ".github" / "agents" / "linkdir").symlink_to(tmp_path, target_is_directory=True)
    assert "topology graph not refreshed (a subdirectory is a symlink)" in kn.refresh(
        repo, "session-end", apply=True).notes
    (repo / ".github" / "agents" / "linkdir").unlink()
    report = kn.refresh(repo, "session-end", apply=True)
    assert report.updated == [".github/agents/references/pipeline-graph.md"]
    assert not list(refs.glob(".*agentteams-tmp"))
    # A symlink planted under the old fixed temp name, or anywhere in references/, stops the refresh.
    victim = tmp_path / "victim.txt"
    victim.write_text("untouched", encoding="utf-8")
    (refs / ".pipeline-graph.md.agentteams-tmp").symlink_to(victim)
    (repo / ".github" / "agents" / "extra.agent.md").write_text("---\nname: Extra\n---\nbody\n", encoding="utf-8")
    report = kn.refresh(repo, "session-end", apply=True)
    assert report.updated == [] and victim.read_text(encoding="utf-8") == "untouched"
    assert "topology graph not refreshed (a file in references/ is a symlink)" in report.notes


def test_a_symlinked_directory_is_not_probed_outside_the_repository(repo: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside2"
    outside.mkdir()
    (repo / "linked").symlink_to(outside, target_is_directory=True)
    path = repo / ".github" / "agents" / "navigator.agent.md"
    path.write_text(AGENT.replace("`data/index.json`", "`linked/missing.md`"), encoding="utf-8")
    assert not any(f.code == "BROKEN_REF" and f.region == kr.LEARNED for f in kn.refresh(repo, "manual").findings)


def test_unknown_event_is_refused(repo: Path) -> None:
    with pytest.raises(ValueError):
        kn.refresh(repo, "deploy")


def test_cli_flag_runs_the_refresh(repo: Path, capsys) -> None:
    from agentteams.cli.app import main as cli_main

    _drop(repo, "data/index.json")
    assert cli_main(["--knowledge-refresh", "--project", str(repo), "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["event"] == "manual" and any(f["code"] == "BROKEN_REF" for f in doc["findings"])
