"""--reorder-agents-md: governance sections first in an existing AGENTS.md, refusals, and the --doctor warning."""

from __future__ import annotations

import contextlib
import io
import os
import re
import subprocess
from pathlib import Path

import pytest

import build_team
from agentteams import analyze, ingest, render
from agentteams.agents_md_order import (
    _GENERATED_NOTES,
    GOVERNANCE_FENCE_IDS,
    governance_ends,
    governance_overruns,
    movable_fences,
    reorder,
    run_reorder_agents_md,
    sections_past_limit,
    verify_reorder,
)
from agentteams.backup import BACKUP_DIR_NAME
from agentteams.budget import AUTHORIZATION_FENCE_IDS
from agentteams.doctor import run_doctor
from agentteams.fences import _TEMPLATE_AUTHORITATIVE_FENCES
from agentteams.frameworks._agents_md_ownership import GOOSE, GOOSE_AGENTS_MD_MARKER, classify_agents_md
from agentteams.frameworks._agents_md_slim import DEV_MERGE_AUTH_REL, expand_dev_merge_stub
from agentteams.frameworks.registry import FRAMEWORKS
from agentteams.multi_sync import run_sync, sync_init
from agentteams.project_notes import PROJECT_LAYOUT_SECTION
from agentteams.rules_projection import ANTIGRAVITY_BUDGET_BYTES
from agentteams.unfenced import validate_fences
from tests.test_goose_sub_recipes_merge import _env, _seed_offline_waiver  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "agentteams" / "templates" / "copilot-instructions.template.md"
BRIEF = ROOT / "examples" / "research-project" / "brief.json"
NOTICE = f"{GOOSE_AGENTS_MD_MARKER} Do not edit. -->\n\n"
HEAD = NOTICE + "# Team\n\n"
RULES_NOTE = "\n".join(_GENERATED_NOTES[0]) + "\n"
#: The seven in an order an older file could have.
SHUFFLED = ("toolchain_group_rule", "constitutional_core", "governed_workspace_term", "dev_merge_rule",
            "managed_merge_rule", "constitutional_rules_baseline", "session_work_rule", "github_management_rule")


def _fence(sid: str, body: str | None = None) -> str:
    return f"<!-- AGENTTEAMS:BEGIN {sid} v=1 -->\n## {sid}\n\n{body or f'Rule of {sid}.'}\n<!-- AGENTTEAMS:END {sid} -->\n"


def _old_order(filler: int = 0, between: bool = True, tail: str = "## Style Rules\n\nShort.\n") -> str:
    parts = [HEAD, _fence("project_overview", "o" * filler or None), "\n"]
    for i, sid in enumerate(SHUFFLED):
        parts += [f"## Note {i}\n\nProject text {i}.\n\n"] if between else []
        parts += [_fence(sid), "\n"]
    return "".join(parts) + tail


def _project(tmp_path: Path, text: str | bytes) -> Path:
    (tmp_path / "AGENTS.md").write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
    return tmp_path


def _read(root: Path) -> str:
    return (root / "AGENTS.md").read_bytes().decode("utf-8")


def _sids(text: str) -> list[str]:
    spans = validate_fences(text)
    assert isinstance(spans, list), spans
    return [s.sid for s in spans]


def _refused(root: Path, capsys: pytest.CaptureFixture[str], **kwargs: bool) -> str:
    """Run the command, require a refusal that leaves the file and the folder as they were, return the message."""
    path = root / "AGENTS.md"
    before, names = (path.read_bytes() if path.is_file() else None), sorted(os.listdir(root))
    assert run_reorder_agents_md(str(root), **kwargs) == 1
    assert (path.read_bytes() if path.is_file() else None) == before
    assert sorted(os.listdir(root)) == names  # no backup, no temp file
    err = capsys.readouterr().err
    assert "refused" in err and "nothing written" in err
    return err


# -- the order is the template's ----------------------------------------------------------------------------------

def test_the_order_is_the_templates() -> None:
    text = TEMPLATE.read_text(encoding="utf-8")
    baseline = text.index("\n## Constitutional Rules\n")  # the adapters render this list as the baseline fence
    order = {sid: text.index(f"<!-- AGENTTEAMS:BEGIN {sid} ") for sid in _sids(text) if sid in GOVERNANCE_FENCE_IDS}
    order["constitutional_rules_baseline"] = baseline
    assert tuple(sorted(order, key=order.__getitem__)) == GOVERNANCE_FENCE_IDS


@pytest.mark.parametrize("framework", ["agents-md", "codex", "goose", "grok"])
def test_a_fresh_render_starts_with_exactly_these_sections(framework: str) -> None:
    """Every section above the project's overview is in the list: a new governance section cannot be missed."""
    manifest = analyze.build_manifest(ingest.load(BRIEF, scan_project=False), framework=framework)
    text = render.resolve_placeholders(TEMPLATE.read_text(encoding="utf-8"), manifest["auto_resolved_placeholders"])
    out = FRAMEWORKS[framework]().render_instructions_file(text, manifest)
    sids = _sids(out)
    present = [sid for sid in GOVERNANCE_FENCE_IDS if sid in sids]
    assert sids[:sids.index("project_overview")] == present
    assert set(GOVERNANCE_FENCE_IDS) - set(present) <= {"session_work_rule", "constitutional_rules_baseline"}


def test_the_sections_are_the_generators() -> None:
    assert set(AUTHORIZATION_FENCE_IDS) < set(GOVERNANCE_FENCE_IDS) <= _TEMPLATE_AUTHORITATIVE_FENCES


# -- the move -----------------------------------------------------------------------------------------------------

def test_old_order_becomes_template_order_and_a_second_run_changes_nothing(tmp_path, capsys):
    old = _old_order()
    root = _project(tmp_path, old)
    (root / "AGENTS.md").chmod(0o640)
    assert run_reorder_agents_md(str(root)) == 0
    new = _read(root)
    assert new.startswith(HEAD + _fence(GOVERNANCE_FENCE_IDS[0]))
    assert _sids(new) == [*GOVERNANCE_FENCE_IDS, "project_overview"]
    assert classify_agents_md(root / "AGENTS.md", repo_root=root) == GOOSE
    assert (root / "AGENTS.md").stat().st_mode & 0o777 == 0o640
    backups = list((root / BACKUP_DIR_NAME).rglob("AGENTS.md*"))
    assert [b.read_bytes().decode("utf-8") for b in backups] == [old]
    out = capsys.readouterr().out
    assert "--- a/AGENTS.md" in out and "byte for byte identical" in out
    assert run_reorder_agents_md(str(root)) == 0
    assert "nothing to do" in capsys.readouterr().out
    assert _read(root) == new and list((root / BACKUP_DIR_NAME).rglob("AGENTS.md*")) == backups


def test_sections_and_project_text_are_the_same_set_in_their_own_order(tmp_path, capsys):
    old = _old_order()
    assert run_reorder_agents_md(str(_project(tmp_path, old))) == 0
    new = _read(tmp_path)
    blocks = [{s.sid: t[s.start:s.end] for s in movable_fences(t)} for t in (old, new)]
    assert blocks[0] == blocks[1]
    assert sorted(new.splitlines(keepends=True)) == sorted(old.splitlines(keepends=True))
    assert re.findall(r"Project text \d", new) == [f"Project text {i}" for i in range(len(SHUFFLED))]
    assert new.index("Project text 0") > new.index("END governed_workspace_term")
    out = capsys.readouterr().out
    for i, sid in enumerate(SHUFFLED):
        line = next(ln for ln in out.splitlines() if ln.startswith("  - line") and ln.endswith(f"## Note {i}"))
        assert f"before {sid}" in line
        number = int(re.search(r"line (\d+)", line).group(1))  # type: ignore[union-attr]
        assert old.splitlines()[number - 1] == f"## Note {i}"


def test_text_still_beside_its_rule_is_not_listed():
    last = GOVERNANCE_FENCE_IDS[-1]
    text = HEAD + _fence(last) + "\nAfter the last.\n\n" + _fence("constitutional_core")
    result = reorder(text)
    assert [ln for ln in result.separated if f"after {last}" in ln] == []
    assert len(result.separated) == 1 and "before constitutional_core" in result.separated[0]


@pytest.mark.parametrize("opening", [
    HEAD, HEAD + "> Conventions for Team.\n\n---\n\n", "# Team\n\n", NOTICE, "\ufeff" + HEAD,
    NOTICE + "<!--\nSECTION MANIFEST\n| a |\n-->\n\n# Team\n\n", "\n" + HEAD, NOTICE + "# Team\n",
])
def test_the_files_own_opening_stays_above(opening: str) -> None:
    text = opening + _fence("project_overview") + "\n" + _fence("dev_merge_rule") + "\n" + _fence("constitutional_core")
    new = reorder(text).text
    assert new.startswith(opening + _fence("constitutional_core"))
    verify_reorder(text, new)
    assert reorder(new).text == new


def test_project_text_under_the_title_goes_below_the_governance():
    intro = "We ship boats.\n\n"
    new = reorder(HEAD + intro + _fence("constitutional_core") + "\nend\n").text
    assert new == HEAD + _fence("constitutional_core") + "\n" + intro + "end\n"


@pytest.mark.parametrize("framework", ["agents-md", "goose"])
def test_a_fresh_render_keeps_every_byte(framework: str) -> None:
    manifest = analyze.build_manifest(ingest.load(BRIEF, scan_project=False), framework=framework)
    text = render.resolve_placeholders(TEMPLATE.read_text(encoding="utf-8"), manifest["auto_resolved_placeholders"])
    fresh = FRAMEWORKS[framework]().render_instructions_file(text, manifest)
    result = reorder(fresh)
    verify_reorder(fresh, result.text)
    assert sorted(result.text) == sorted(fresh) and _sids(result.text) == _sids(fresh)


def test_crlf_file_keeps_its_bytes(tmp_path, capsys):
    old = _old_order().replace("\n", "\r\n")
    assert run_reorder_agents_md(str(_project(tmp_path, old))) == 0
    new = _read(tmp_path)
    assert sorted(new.splitlines(keepends=True)) == sorted(old.splitlines(keepends=True))
    assert new == reorder(_old_order()).text.replace("\n", "\r\n")


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
@pytest.mark.parametrize("old", [
    _old_order(tail="Last line.\n"),
    _old_order(tail=_fence("grok_runtime")),
    HEAD + "Text.\n\n" + _fence("dev_merge_rule") + "\n" + _fence("constitutional_core"),
    HEAD + "Text.\n" + _fence("dev_merge_rule") + _fence("constitutional_core"),
    HEAD + _fence("constitutional_core"),
], ids=["text", "other-fence", "governance", "governance-tight", "in-order"])
def test_missing_final_newline_stays_missing(tmp_path, capsys, eol: str, old: str):
    old = old.replace("\n", eol)[:-len(eol)]
    assert run_reorder_agents_md(str(_project(tmp_path, old))) == 0
    new = _read(tmp_path)
    verify_reorder(old, new)
    assert len(new) == len(old) and sorted(new) == sorted(old)
    assert reorder(new).text == new
    blocks = [{s.sid: t[s.start:s.end].rstrip("\r\n") for s in movable_fences(t)} for t in (old, new)]
    assert blocks[0] == blocks[1]


def test_paragraphs_a_section_kept_apart_do_not_run_together():
    """Without a blank line, ``A`` and ``---`` would become a heading."""
    old = HEAD + "A\n" + _fence("constitutional_core") + "---\nB\n"
    new = reorder(old).text
    assert new.endswith("A\n\n---\nB\n")
    verify_reorder(old, new)
    assert reorder(new).text == new


def test_text_between_sections_in_order_moves_only_when_it_pushes_one_past_the_limit(tmp_path, capsys):
    """The project's rules heading sits under the baseline in a fresh render; short text there harms nothing."""
    def text(body: str) -> str:
        return (HEAD + _fence("constitutional_core") + f"\n## Extra\n\n{body}\n\n" + _fence("dev_merge_rule") + "\n"
                + _fence("project_overview"))

    root = _project(tmp_path, text("short"))
    assert run_reorder_agents_md(str(root)) == 0
    assert "nothing to do" in capsys.readouterr().out and _read(root) == text("short")
    long = text("x" * ANTIGRAVITY_BUDGET_BYTES)
    _refused(_project(tmp_path, long), capsys)  # the move cuts more off a line that already crossed the limit
    assert run_reorder_agents_md(str(root), accept_truncated_project_rules=True) == 0
    out = capsys.readouterr().out
    assert "sat after constitutional_core and before dev_merge_rule: ## Extra" in out
    assert governance_overruns(_read(root)) == [] and _read(root) == reorder(long).text != long


# -- verify_reorder: what the report's claim rests on ---------------------------------------------------------------

def test_verify_accepts_a_real_reorder():
    old = _old_order()
    verify_reorder(old, reorder(old).text)


@pytest.mark.parametrize(("find", "replace", "match"), [
    ("Rule of dev_merge_rule.", "Rule of dev_merge_rule!", "section was added"),
    (_fence("session_work_rule"), "", "section was added"),
    ("Project text 3.", "Project text 33.", "outside the governance"),
    ("Project text 3.\n", "", "outside the governance"),
    ("Short.\n", "Short.\n\n", "blank lines"),
    ("Project text 3.\n", "Project text 3.\n\n", "blank lines"),
    ("Project text 3.\n", "Project text 3.\n" + "\n" * 7, "blank lines"),
    ("Project text 3.\n\n", "Project text 3.\n", "blank lines"),
    (_fence("session_work_rule") + "\n", _fence("session_work_rule") + "\n\n", "blank lines"),
    (_fence("session_work_rule") + "\n", _fence("session_work_rule"), "blank lines"),
    ("# Team\n", "# Other\n", "own opening"),
    (_fence("constitutional_core"), _fence("constitutional_core") + "stray\n", "between the governance"),
])
def test_verify_rejects_any_other_change(find: str, replace: str, match: str) -> None:
    old = _old_order()
    new = reorder(old).text
    assert new.count(find) == 1
    with pytest.raises(ValueError, match=match):
        verify_reorder(old, new.replace(find, replace))


def test_verify_allows_the_one_blank_line_the_move_adds_and_no_other():
    old = HEAD + "A\n" + _fence("constitutional_core") + "---\nB\n"
    good = HEAD + _fence("constitutional_core") + "A\n\n---\nB\n"
    assert reorder(old).text == good
    verify_reorder(old, good)
    for bad in (good.replace("A\n\n", "A\n"), good.replace("A\n\n", "A\n\n\n"), good.replace("B\n", "\nB\n"),
                good.replace("A\n\n", "\nA\n\n"), good + "\n"):
        with pytest.raises(ValueError, match="blank lines"):
            verify_reorder(old, bad)
    with pytest.raises(ValueError, match="own opening"):  # above the title is not the file's own opening either
        verify_reorder(old, good.replace(HEAD + _fence("constitutional_core"),
                                         NOTICE + _fence("constitutional_core") + "# Team\n\n"))


def test_verify_rejects_a_wrong_order():
    old = _old_order()
    with pytest.raises(ValueError, match="not first and in template order"):
        verify_reorder(old, old)
    text = reorder(old).text
    swapped = text.replace("Project text 1", "@").replace("Project text 2", "Project text 1").replace(
        "@", "Project text 2")
    with pytest.raises(ValueError, match="lost its order"):
        verify_reorder(old, swapped)


# -- refusals -------------------------------------------------------------------------------------------------------

_CORE = _fence("constitutional_core")


@pytest.mark.parametrize(("text", "match"), [
    (HEAD + _CORE + _CORE, "Duplicate"),
    (HEAD + _fence("dev_merge_rule", _CORE), "Nested"),
    (HEAD + _CORE.split("<!-- AGENTTEAMS:END")[0], "Unclosed"),
    (HEAD + "x\n<!-- AGENTTEAMS:END dev_merge_rule -->\n" + _CORE, "Orphan END"),
    (HEAD + _CORE + _fence("dev_merge_rule").replace("<!-- AGENTTEAMS", "<!--AGENTTEAMS"), "misspelled"),
    (HEAD + "```\n" + _CORE + "```\n", "code block"),
    (HEAD + "~~~md\n" + _fence("project_overview") + "~~~\n" + _CORE, "code block"),
    (HEAD + _fence("dev_merge_rule", "```\nopen") + _CORE, "code block"),
    (HEAD + "text " + _CORE, "shares its line"),
    (HEAD + _CORE.rstrip("\n") + " text\n", "shares its line"),
    (HEAD + "<!--\nhidden\n" + _CORE + "\nrest\n", "not closed"),
    (HEAD + "<!-- AGENTTEAMS-BRIDGE:BEGIN x v=1 -->\n" + _CORE + "<!-- AGENTTEAMS-BRIDGE:END x -->\n", "BRIDGE"),
    (NOTICE.replace(" -->", "") + _CORE, "not closed"),
    ("# Hand written\n\nText.\n", "foreign"),
    ("# Hand written\n\n" + _fence("grok_runtime"), "no governance section"),
])
def test_unsafe_files_are_refused(tmp_path, capsys, text: str, match: str):
    assert match in _refused(_project(tmp_path, text), capsys)


def test_symlinked_nonregular_missing_and_non_utf8_files_are_refused(tmp_path, capsys):
    real = tmp_path / "real.md"
    real.write_text(_old_order(), encoding="utf-8")
    for name in ("link", "dir", "none", "latin"):
        (tmp_path / name).mkdir()
    (tmp_path / "link" / "AGENTS.md").symlink_to(real)
    (tmp_path / "dir" / "AGENTS.md").mkdir()
    (tmp_path / "latin" / "AGENTS.md").write_bytes(_old_order().encode() + b"\xff\n")
    assert "symlink" in _refused(tmp_path / "link", capsys)
    assert "not a regular file" in _refused(tmp_path / "dir", capsys)
    assert "does not exist" in _refused(tmp_path / "none", capsys)
    assert "not UTF-8" in _refused(tmp_path / "latin", capsys)
    assert real.read_text(encoding="utf-8") == _old_order()


def test_governance_that_still_does_not_fit_is_refused(tmp_path, capsys):
    """A signed integration-branch file brings the full rule back; here it is made large enough not to fit."""
    text = _old_order().replace("Rule of dev_merge_rule.", "x" * ANTIGRAVITY_BUDGET_BYTES)
    err = _refused(_project(tmp_path, text), capsys, accept_truncated_project_rules=True)
    assert "dev_merge_rule ends at byte" in err and "Shorten by at least" in err
    assert re.search(r"dev_merge_rule \d+ B, ", err) and "agentteams --update --merge" in err


def test_a_signed_integration_branch_rule_that_no_longer_fits_is_refused(tmp_path, capsys, _env):  # noqa: F811
    """With real rendered text: the stub fits, the full rule plus a long toolchain section does not."""
    _build(tmp_path)
    path = tmp_path / "AGENTS.md"
    (tmp_path / DEV_MERGE_AUTH_REL).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / DEV_MERGE_AUTH_REL).write_text("present", encoding="utf-8")
    stub = path.read_text(encoding="utf-8")
    ends = dict(governance_ends(reorder(stub).text))
    room = ANTIGRAVITY_BUDGET_BYTES - max(ends.values())
    assert room > 0
    end_core = "<!-- AGENTTEAMS:END constitutional_core -->"
    tight = stub.replace(end_core, "y" * (room - 50) + "\n" + end_core)
    assert governance_overruns(reorder(tight).text) == []
    path.write_text(expand_dev_merge_stub(tight), encoding="utf-8")
    assert "would still not fit" in _refused(tmp_path, capsys, accept_truncated_project_rules=True)


@pytest.mark.parametrize("heading", ["## Project-Specific Rules", "## Project Constitutional Rules (extensions)",
                                     "## Constitutional Rules"])
def test_project_rules_past_the_limit_need_the_flag(tmp_path, capsys, heading: str):
    root = _project(tmp_path, _old_order(ANTIGRAVITY_BUDGET_BYTES, tail=f"{heading}\n\n- Never deploy on Friday.\n"))
    err = _refused(root, capsys)
    assert heading[3:] in err and "--accept-truncated-project-rules" in err
    _refused(root, capsys, dry_run=True)
    assert run_reorder_agents_md(str(root), accept_truncated_project_rules=True) == 0
    out = capsys.readouterr().out
    assert f"  - {heading[3:]} (ends at byte" in out and "the project's own rules" in out
    assert run_reorder_agents_md(str(root)) == 0  # already in order: nothing would be cut that is not cut now


def test_empty_project_rules_sections_do_not_block(tmp_path, capsys):
    tail = "## Project Constitutional Rules (extensions)\n\n## Project-Specific Rules\n\n" + RULES_NOTE
    assert run_reorder_agents_md(str(_project(tmp_path, _old_order(ANTIGRAVITY_BUDGET_BYTES, tail=tail)))) == 0
    assert "  - Project-Specific Rules (ends at byte" in capsys.readouterr().out


def test_every_section_still_past_the_limit_is_named(tmp_path, capsys):
    tail = "## Style Rules\n\n```\n# not a heading\n```\n\n" + _fence("grok_runtime") + "\n## Last\n\nx\n"
    assert run_reorder_agents_md(str(_project(tmp_path, _old_order(ANTIGRAVITY_BUDGET_BYTES, False, tail)))) == 0
    out = capsys.readouterr().out
    listed = [re.sub(r" \(ends.*", "", ln[4:]) for ln in out.splitlines() if ln.startswith("  - ") and "(ends" in ln]
    assert listed == ["project_overview", "Style Rules", "grok_runtime", "Last"]
    new = _read(tmp_path)
    ends = {s.name: s.end for s in sections_past_limit(new)}
    assert ends["Last"] == len(new.rstrip("\n").encode("utf-8"))


def test_a_section_the_move_pushes_out_is_marked(tmp_path, capsys):
    text = (HEAD + _fence("project_overview", "o" * (ANTIGRAVITY_BUDGET_BYTES - 400)) + "\n## Small\n\ntext\n\n"
            + "".join(_fence(s) + "\n" for s in SHUFFLED))
    assert run_reorder_agents_md(str(_project(tmp_path, text)), accept_truncated_project_rules=True) == 0
    line = next(ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("  - Small (ends"))
    assert "was within the limit before" in line


@pytest.mark.parametrize(("middle", "name"), [
    ("## Team Limits\n\nNever deploy on Friday.\n\n", "Team Limits"),
    ("Never deploy on Friday.\n\n", "Team"),  # no heading of its own: it belongs to the title
    (_fence("write_policy") + "\n", "write_policy"),
    (_fence("codex_write_policy") + "\n", "codex_write_policy"),
])
def test_text_the_move_would_push_out_needs_the_flag(tmp_path, capsys, middle: str, name: str):
    """A project can write a rule under any heading, so none may be cut off with only a report."""
    def text(filler: int) -> str:
        return (HEAD + _fence("project_overview", "o" * filler) + "\n" + middle
                + "".join(_fence(s, "g" * 2600) + "\n" for s in SHUFFLED))

    root = _project(tmp_path, text(9000))
    err = _refused(root, capsys)
    assert f"{name} ends at byte" in err and "--accept-truncated-project-rules" in err
    assert run_reorder_agents_md(str(root), accept_truncated_project_rules=True) == 0
    line = next(ln for ln in capsys.readouterr().out.splitlines() if ln.startswith(f"  - {name} (ends"))
    assert "was within the limit before" in line
    assert run_reorder_agents_md(str(_project(tmp_path, text(ANTIGRAVITY_BUDGET_BYTES)))) == 0  # was past it already


@pytest.mark.parametrize(("middle", "name"), [
    ("## Team Limits\n\nNever deploy on Friday.\n\n{filler}\n", "Team Limits"),
    ("## Team\n\nIntro.\n\n### Limits\n\nNever deploy on Friday.\n\n{filler}\n", "Team"),
    ("## Team\n\nNever deploy on Friday. {long}\n\n", "Team"),  # one line across the limit
    ("<!-- AGENTTEAMS:BEGIN write_policy v=1 -->\nNever deploy on Friday.\n\n{filler}"
     "<!-- AGENTTEAMS:END write_policy -->\n\n", "write_policy"),
])
def test_a_section_across_the_limit_is_not_cut_further_without_the_flag(tmp_path, capsys, middle: str, name: str):
    """It ended past the limit before, but the rule at its start did not."""
    middle = middle.format(filler="- filler text\n" * 2000, long="x" * 20000)
    text = (HEAD + _fence("project_overview", "o" * 9000) + "\n" + middle
            + "".join(_fence(s, "g" * 2600) + "\n" for s in SHUFFLED))
    root = _project(tmp_path, text)
    assert f"{name} ends at byte" in _refused(root, capsys)
    assert run_reorder_agents_md(str(root), accept_truncated_project_rules=True) == 0
    assert _read(root).encode("utf-8").index(b"Never deploy") > ANTIGRAVITY_BUDGET_BYTES
    line = next(ln for ln in capsys.readouterr().out.splitlines() if ln.startswith(f"  - {name} (ends"))
    assert "the move cuts off more of it" in line


@pytest.mark.parametrize("section", [
    "## Project-Specific Rules\n\n" + RULES_NOTE + "\n> Never deploy on Friday.\n",  # a quote of its own
    "## Project-Specific Rules\n\n" + RULES_NOTE + "> Never deploy on Friday.\n",  # no blank line between
    "## Project-Specific Rules\n\n" + RULES_NOTE.rstrip() + " Never deploy on Friday.\n",  # the note, edited
    "## Project-Specific Rules\n\n" + RULES_NOTE + "\n- Never deploy on Friday.\n",
    PROJECT_LAYOUT_SECTION + "> Never deploy on Friday.\n",
    "## Never deploy on Friday.\n",  # the heading is the rule
])
def test_only_the_generated_note_itself_counts_as_empty(tmp_path, capsys, section: str):
    text = (HEAD + _fence("project_overview", "o" * 9000) + "\n" + section + "\n"
            + "".join(_fence(s, "g" * 2600) + "\n" for s in SHUFFLED))
    assert "--accept-truncated-project-rules" in _refused(_project(tmp_path, text), capsys)


def test_the_generated_note_is_the_templates():
    assert "## Project-Specific Rules\n\n" + RULES_NOTE in TEMPLATE.read_text(encoding="utf-8")


def test_generated_sections_and_empty_headings_may_be_pushed_out(tmp_path, capsys):
    text = (HEAD + _fence("project_overview", "o" * 9000) + PROJECT_LAYOUT_SECTION + "\n## Style Rules\n\n"
            + "".join(_fence(s, "g" * 2600) + "\n" for s in SHUFFLED))
    assert run_reorder_agents_md(str(_project(tmp_path, text))) == 0
    out = capsys.readouterr().out
    assert "project_overview (ends at byte" in out and "Project Layout (ends at byte" in out


def test_a_repeated_heading_does_not_hide_a_pushed_out_section(tmp_path, capsys):
    text = (HEAD + _fence("project_overview", "o" * 9000) + "\n## Notes\n\nNever deploy on Friday.\n\n"
            + "".join(_fence(s, "g" * 2600) + "\n" for s in SHUFFLED) + "## Notes\n\n" + "n" * 9000 + "\n")
    assert "Notes ends at byte" in _refused(_project(tmp_path, text), capsys)


def test_a_failed_backup_or_a_concurrent_edit_writes_nothing(tmp_path, capsys, monkeypatch):
    import agentteams.backup as backup

    root = _project(tmp_path, _old_order())

    def boom(*_a: object, **_k: object) -> None:
        raise PermissionError("denied")

    real = backup.backup_output_dir
    monkeypatch.setattr(backup, "backup_output_dir", boom)
    assert "backup failed" in _refused(root, capsys)

    def edits(*args: object, **kwargs: object) -> object:
        result = real(*args, **kwargs)  # type: ignore[arg-type]
        (root / "AGENTS.md").write_text("someone else's edit", encoding="utf-8")
        return result

    monkeypatch.setattr(backup, "backup_output_dir", edits)
    assert run_reorder_agents_md(str(root)) == 1
    assert "changed while running" in capsys.readouterr().err
    assert _read(root) == "someone else's edit"


# -- the command line, --check, --update --merge, sync, --doctor ------------------------------------------------------

def _build(root: Path, *flags: str) -> int:
    _seed_offline_waiver(FRAMEWORKS["goose"]().get_agents_dir(root))
    return build_team.main(["--description", str(BRIEF), "--project", str(root), "--framework", "goose", *flags,
                            "--yes", "--no-scan", "--security-offline"])


def test_cli_dry_run_writes_nothing_then_the_command_writes(tmp_path, capsys):
    from agentteams.cli.app import main

    root = _project(tmp_path, _old_order())
    assert main(["--reorder-agents-md", "--dry-run", "--project", str(root)]) == 0
    out = capsys.readouterr().out
    assert "+++ b/AGENTS.md" in out and "dry run; nothing written" in out
    assert _read(root) == _old_order() and os.listdir(root) == ["AGENTS.md"]
    assert main(["--reorder-agents-md", "--project", str(root)]) == 0
    assert _read(root) == reorder(_old_order()).text


@pytest.mark.parametrize("argv", [["--accept-truncated-project-rules"], ["--reorder-agents-md", "--check"],
                                  ["--reorder-agents-md", "--update", "--merge"]])
def test_cli_rejects_combinations_that_would_be_ignored(argv: list[str], capsys) -> None:
    from agentteams.cli.app import main

    with pytest.raises(SystemExit) as caught:
        main(argv)
    assert caught.value.code == 2 and "--reorder-agents-md" in capsys.readouterr().err


def test_update_merge_and_check_keep_either_order(tmp_path, capsys, _env):  # noqa: F811
    """An update never reorders: an old-order file keeps its order, and a reordered file keeps the new one."""
    assert _build(tmp_path) == 0
    path = tmp_path / "AGENTS.md"
    fresh = path.read_text(encoding="utf-8")
    first = movable_fences(fresh)[0].start
    blocks = {s.sid: fresh[s.start:s.end] for s in movable_fences(fresh)}
    rest = fresh
    for sid in GOVERNANCE_FENCE_IDS:
        rest = rest.replace(blocks.get(sid, ""), "")
    ours = [blocks[sid] for sid in reversed(GOVERNANCE_FENCE_IDS) if sid in blocks]
    old = rest.rstrip("\n") + "\n\n" + "\n".join(ours)
    assert fresh[:first] == old[:first]
    assert run_reorder_agents_md(str(tmp_path)) == 0  # a fresh file is already in place, so --check stays clean
    assert path.read_text(encoding="utf-8") == fresh
    path.write_text(old, encoding="utf-8")
    assert _build(tmp_path, "--update", "--merge") == 0
    old = path.read_text(encoding="utf-8")
    assert _sids(old)[-1] == "constitutional_core"
    checked = _build(tmp_path, "--check")  # compares bytes with the render, so any other layout is drift

    assert run_reorder_agents_md(str(tmp_path), accept_truncated_project_rules=True) == 0
    new = path.read_text(encoding="utf-8")
    assert _sids(new) == _sids(fresh) != _sids(old)
    assert _build(tmp_path, "--check") == checked
    assert path.read_text(encoding="utf-8") == new
    assert _build(tmp_path, "--update", "--merge") == 0
    assert path.read_text(encoding="utf-8") == new


def test_a_sync_after_a_reorder_keeps_the_order(tmp_path):
    def git(*args: str) -> None:
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=tmp_path, check=True,
                       capture_output=True)

    pin = tmp_path / ".github" / "agents"
    pin.mkdir(parents=True)
    agent = pin / "orchestrator.agent.md"
    agent.write_text("---\nname: orchestrator\ndescription: Routes.\ntools: [edit]\n---\n\n# orchestrator\n\nRoutes.\n",
                     encoding="utf-8")
    instructions = tmp_path / ".github" / "copilot-instructions.md"
    instructions.write_text("# Team\n\n" + "".join(_fence(s) + "\n" for s in ("project_overview", *SHUFFLED)),
                            encoding="utf-8")
    git("init", "-q")
    git("add", "-Af")
    git("commit", "-qm", "c")
    with contextlib.redirect_stdout(io.StringIO()):
        sync_init(tmp_path, pin="copilot-vscode", frameworks=["copilot-vscode", "goose"])
        assert [s for s in _sids(_read(tmp_path)) if s in SHUFFLED] == list(SHUFFLED)
        assert run_reorder_agents_md(str(tmp_path)) == 0
        git("add", "-Af")
        git("commit", "-qm", "reordered")
        instructions.write_text(instructions.read_text(encoding="utf-8").replace(
            "Rule of project_overview.", "A new overview."), encoding="utf-8")
        agent.write_text(agent.read_text(encoding="utf-8") + "\nMore.\n", encoding="utf-8")
        run_sync(tmp_path)
    after = _read(tmp_path)
    assert [s for s in _sids(after) if s in SHUFFLED] == list(GOVERNANCE_FENCE_IDS)
    assert reorder(after).text == after


def test_doctor_warns_on_an_old_order_file_and_is_silent_after(tmp_path, capsys):
    root = _project(tmp_path, _old_order(ANTIGRAVITY_BUDGET_BYTES))
    run_doctor(str(root))
    warning = next(ln for ln in capsys.readouterr().out.splitlines() if "--reorder-agents-md" in ln)
    assert "WARN AGENTS.md" in warning and "--project ." in warning
    for sid in GOVERNANCE_FENCE_IDS:  # the core, the baseline and the definition too
        assert f"{sid} ends at byte" in warning
    assert run_reorder_agents_md(str(root)) == 0
    capsys.readouterr()
    run_doctor(str(root))
    out = capsys.readouterr().out
    assert "--reorder-agents-md" not in out and "exceeds Antigravity cap" in out


def test_doctor_says_when_it_could_not_check(tmp_path, capsys):
    _project(tmp_path, HEAD + "x" * ANTIGRAVITY_BUDGET_BYTES + "\n" + _CORE + _CORE)
    run_doctor(str(tmp_path))
    assert "could not check that the governance sections" in capsys.readouterr().out


def test_overrun_boundary():
    core = HEAD + _CORE
    pad = ANTIGRAVITY_BUDGET_BYTES - len(core.rstrip("\n").encode("utf-8"))
    exact = core.replace("Rule of", "é" * (pad // 2) + "z" * (pad % 2) + "Rule of")
    assert governance_overruns(exact) == []
    assert governance_overruns(exact.replace("Rule of", "Rule  of")) == [
        ("constitutional_core", ANTIGRAVITY_BUDGET_BYTES + 1)]
