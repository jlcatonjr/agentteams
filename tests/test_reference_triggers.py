"""A reference an agent body points at must exist, and an agent told to read one must be able to read.

Moving procedures and catalogues out of agent bodies only works if every pointer left behind resolves.
Two checks over the example briefs rendered for the six frameworks:

1. Every backticked ``references/...`` path in a rendered agent body resolves to a file in that
   framework's output. A bare ``references/X`` resolves to the framework's real references directory
   (``references/`` inside its agents directory); a path with a directory prefix (for example
   ``.github/agents/references/X``) resolves from the project root.
2. Every agent whose body has a **read line** (a line naming a backticked ``references/…reference.md``
   file) declares a read tool, where the framework has a per-agent tool list: ``read`` in Copilot's
   ``tools:``, ``Read`` in Claude's. Codex (``sandbox_mode`` always permits reads), Goose (extensions)
   and agents-md (no tool list) have no per-agent read grant to check.

Output that already violates either check is recorded in a named known-gaps table below. Each entry must
still be a real gap (a stale entry fails), so the tables can only shrink; a later change that closes a gap
removes its entry.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

import pytest

from agentteams.frameworks.registry import agents_dir_for
from agentteams.redteam.workflow_spec import fence_body_span
from agentteams.yaml_frontmatter import parse_yaml_front_matter
from tests import _rendered_bodies as R

#: Frameworks with a per-agent tool list, and the read tool's name in it.
READ_TOOL = {"copilot-vscode": "read", "copilot-cli": "read", "claude": "read"}

READ_LINE_RE = re.compile(r"`(?:[\w.-]+/)*references/[\w./-]+\.reference\.md`")

#: Backticked reference paths that no render produces today, with the reason. Empty this table.
KNOWN_DANGLING: dict[str, str] = {
    # Written at run time by an agent or another command, not by a render.
    "references/delivery-receipt.json": "written by a delivery run",
    "references/eval-suite.json": "written by the eval-suite command",
    "references/memory-index.json": "written by the memory-index build",
    "references/model-routing.json": "written when model routing is configured",
    "references/security-waivers.log.csv": "created with the first signed waiver",
    "references/bibliography.bib": "supplied by a research project",
    # Named at the project root, but no render writes the file.
    "references/bridge-refresh-safety.md": "named by four agents; no template emits it",
    # Created by the agent that owns it, in the team's own agents directory ({agents}: see AGENTS_DIRS).
    "{agents}/references/defaults-audit.csv": "written by content-enricher",
    "{agents}/references/project-map.md": "written by navigator",
    "{agents}/references/project-references.bib": "supplied by the project",
}

#: Each framework's agents directory, as a body writes it. A path under one is reported as ``{agents}/…``.
AGENTS_DIRS: dict[str, str] = {fw: agents_dir_for(fw, Path(".")).as_posix() for fw in R.FRAMEWORKS}

#: Agents whose body has a read line but whose tool list has no read tool. Empty this table.
KNOWN_NO_READ_TOOL: dict[str, str] = {
    "agent-updater": "names reference files; tools are edit, search, execute, agent",
    "cleanup": "names reference files; tools are edit, search, execute",
}

#: Interop targets whose projected bodies point at references the projection does not copy.
KNOWN_INTEROP_GAPS: dict[str, str] = {
    "codex": "interop does not copy references into the target tree",
}


def resolves(path: str, root: Path, references: Path) -> bool:
    """Whether a backticked *path* names an existing file for a team rooted at *root*.

    Args:
        path: The path as written in the body.
        root: The project root.
        references: The framework's references directory.

    Returns:
        True when the file exists.
    """
    if path.startswith("references/"):
        return (references / path[len("references/"):]).is_file()
    return (root / path).is_file()


def _normalised(path: str) -> str:
    for agents in sorted(set(AGENTS_DIRS.values()), key=len, reverse=True):
        if path.startswith(agents + "/"):
            return "{agents}" + path[len(agents):]
    return path


def dangling(bodies: dict[str, str], root: Path, references: Path) -> dict[str, set[str]]:
    """Map each unresolved reference path (agents directory shown as ``{agents}``) to the agents naming it."""
    out: dict[str, set[str]] = {}
    for slug, body in bodies.items():
        for path in set(R.REFERENCE_PATH_RE.findall(body)):
            if not resolves(path, root, references):
                out.setdefault(_normalised(path), set()).add(slug)
    return out


def foreign_reference_paths(framework: str, bodies: dict[str, str]) -> dict[str, set[str]]:
    """Reference paths under another framework's agents directory (a Copilot path in a Claude team)."""
    own = AGENTS_DIRS[framework]
    others = {d for d in AGENTS_DIRS.values() if d != own and not own.startswith(d + "/")}
    out: dict[str, set[str]] = {}
    for slug, body in bodies.items():
        for path in set(R.REFERENCE_PATH_RE.findall(body)):
            if any(path.startswith(d + "/references/") for d in others) and not path.startswith(own + "/"):
                out.setdefault(path, set()).add(slug)
    return out


#: Foreign paths that come from a brief, not a template. Empty this table.
KNOWN_FOREIGN: dict[str, str] = {
    ".github/agents/references/project-references.bib": "the project-repositories brief's reference_db_path",
}


@pytest.mark.parametrize("framework", R.FRAMEWORKS)
def test_no_body_names_another_frameworks_references(framework: str) -> None:
    found = {p: sorted(s) for brief in R.BRIEFS for p, s in foreign_reference_paths(
        framework, R.bodies(brief, framework)).items() if p not in KNOWN_FOREIGN}
    assert not found, f"{framework}: bodies name another framework's references directory: {found}"


def test_no_known_foreign_entry_is_stale() -> None:
    seen = {p for fw in R.FRAMEWORKS for b in R.BRIEFS for p in foreign_reference_paths(fw, R.bodies(b, fw))}
    assert set(KNOWN_FOREIGN) <= seen, f"KNOWN_FOREIGN entries no longer seen: {set(KNOWN_FOREIGN) - seen}"


def test_a_foreign_reference_path_is_caught() -> None:
    """Negative control: a Copilot references path in a Claude body is reported; the Claude one is not."""
    bodies = {"navigator": "Keep `.github/agents/references/project-map.md` current.",
              "cleanup": "Keep `.claude/agents/references/project-map.md` current."}
    assert foreign_reference_paths("claude", bodies) == {
        ".github/agents/references/project-map.md": {"navigator"}}


def tool_names(text: str) -> set[str]:
    """Lower-cased tool names from an agent file's ``tools:`` front matter (list or comma form)."""
    yaml_text, _ = parse_yaml_front_matter(text)
    m = re.search(r"(?m)^tools:\s*(.*)$", yaml_text or "")
    return {t.strip(" '\"[]").lower() for t in m.group(1).split(",")} if m else set()


def readers_without_read(framework: str, files: dict[str, Path]) -> set[str]:
    """Agents whose body has a read line but whose tool list lacks the framework's read tool."""
    out = set()
    for slug, path in files.items():
        text = path.read_text(encoding="utf-8")
        if READ_LINE_RE.search(R.body_of(framework, text)) and READ_TOOL[framework] not in tool_names(text):
            out.add(slug)
    return out


def _all_dangling() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for brief in R.BRIEFS:
        for framework in R.FRAMEWORKS:
            found = dangling(R.bodies(brief, framework), R.render(brief, framework), R.references_dir(brief, framework))
            for path, slugs in found.items():
                out.setdefault(path, set()).update(f"{framework}:{s}" for s in slugs)
    return out


@pytest.fixture(scope="module")
def all_dangling() -> dict[str, set[str]]:
    return _all_dangling()


def test_every_reference_path_resolves(all_dangling: dict[str, set[str]]) -> None:
    new = {p: sorted(s) for p, s in all_dangling.items() if p not in KNOWN_DANGLING}
    assert not new, f"agent bodies name reference files the render does not produce: {new}"


def test_no_known_dangling_entry_is_stale(all_dangling: dict[str, set[str]]) -> None:
    stale = sorted(set(KNOWN_DANGLING) - set(all_dangling))
    assert not stale, f"KNOWN_DANGLING entries that now resolve everywhere; remove them: {stale}"


def test_every_reader_has_a_read_tool() -> None:
    found: set[str] = set()
    for brief in R.BRIEFS:
        for framework in READ_TOOL:
            found |= readers_without_read(framework, R.agent_files(brief, framework))
    new = sorted(found - set(KNOWN_NO_READ_TOOL))
    stale = sorted(set(KNOWN_NO_READ_TOOL) - found)
    assert not new, f"agents told to read a reference cannot read: {new}. Add the read tool to the template."
    assert not stale, f"KNOWN_NO_READ_TOOL entries that are fixed; remove them: {stale}"


def test_a_dangling_reference_is_caught() -> None:
    """Negative control: a real body with one invented reference path gains exactly that dangling path."""
    brief, framework = "software-project", "claude"
    bodies = dict(R.bodies(brief, framework))
    root, refs = R.render(brief, framework), R.references_dir(brief, framework)
    before = dangling(bodies, root, refs)
    bodies["navigator"] += "\nBefore step 1, read `references/no-such-procedure.reference.md`.\n"
    after = dangling(bodies, root, refs)
    assert set(after) - set(before) == {"references/no-such-procedure.reference.md"}
    assert resolves("references/instruction-authority.reference.md", root, refs)
    assert not resolves("references/instruction-authority.reference.md", root, root / "nowhere")


def test_a_reader_without_read_is_caught(tmp_path: Path) -> None:
    """Negative control: dropping ``read`` from a real reader's tools makes it a violation."""
    files = R.agent_files("software-project", "copilot-vscode")
    text = files["navigator"].read_text(encoding="utf-8")
    assert READ_LINE_RE.search(R.body_of("copilot-vscode", text)) and "read" in tool_names(text)
    stripped = tmp_path / "navigator.agent.md"
    stripped.write_text(re.sub(r"(?m)^(tools:.*?)'read',\s*", r"\1", text, count=1), encoding="utf-8")
    assert readers_without_read("copilot-vscode", {"navigator": stripped}) == {"navigator"}
    assert readers_without_read("copilot-vscode", {"navigator": files["navigator"]}) == set()


def test_codex_interop_projection_references() -> None:
    """A Copilot team projected into Codex in another project: every reference path must resolve there."""
    pytest.importorskip("jsonschema")
    from agentteams.interop import run_interop

    source_root = R.render("software-project", "copilot-vscode")
    source = agents_dir_for("copilot-vscode", source_root)
    slugs = ",".join(sorted(R.agent_files("software-project", "copilot-vscode")))
    target_root = Path(tempfile.mkdtemp(prefix="codex-interop-"))
    try:
        target = agents_dir_for("codex", target_root)
        (target / "references").mkdir(parents=True)
        log = "security-decisions.log.csv"  # the cooperative opt-in is recorded there
        shutil.copyfile(source / "references" / log, target / "references" / log)
        result = run_interop(source, "codex", target, source_framework="copilot-vscode", allow_cooperative=slugs)
        assert result.success, result.errors
        bodies = {p.stem: R.body_of("codex", p.read_text(encoding="utf-8")) for p in target.glob("*.toml")}
        assert bodies
        found = {p: s for p, s in dangling(bodies, target_root, target / "references").items()
                 if p not in KNOWN_DANGLING}
    finally:
        shutil.rmtree(target_root, ignore_errors=True)
    if "codex" in KNOWN_INTEROP_GAPS:
        assert found, "the Codex interop projection now resolves its references; remove its KNOWN_INTEROP_GAPS entry"
    else:
        assert not found, f"the Codex interop projection names reference files it does not copy: {found}"


def _fence(text: str, sid: str) -> str:
    span = fence_body_span(text, sid)
    assert span, f"no parseable {sid} fence"  # an unparsed fence must fail, not compare as empty
    return text[slice(*span)]


def index_problems(body: str, reference: str) -> list[str]:
    """Problems with the orchestrator's workflow index against its procedures reference.

    Every ``###`` heading inside the reference's ``workflow_procedures`` fence must head a section of the
    body's ``available_workflows`` index and the other way round; the index must carry its read line; and
    the body must hold a ``Project Workflows`` section outside every fence.
    """
    index, procedures = _fence(body, "available_workflows"), _fence(reference, "workflow_procedures")
    heads = re.compile(r"(?m)^### (.+?)\s*$")
    a, b = heads.findall(index), heads.findall(procedures)
    out = [f"in the reference, not the index: {h}" for h in b if h not in a]
    out += [f"in the index, not the reference: {h}" for h in a if h not in b]
    if not READ_LINE_RE.search(index):
        out.append("the index has no read line")
    outside = re.sub(r"(?s)<!-- AGENTTEAMS:BEGIN (\w+) .*?<!-- AGENTTEAMS:END \1 -->", "", body)
    if "### Project Workflows (User-Editable)" not in outside:
        out.append("no Project Workflows section outside the fences")
    return out


@pytest.mark.parametrize("framework", R.FRAMEWORKS)
def test_the_workflow_index_matches_its_procedures(framework: str) -> None:
    body = R.bodies("software-project", framework)["orchestrator"]
    ref = (R.references_dir("software-project", framework) / "orchestrator-workflows.reference.md").read_text(
        encoding="utf-8")
    assert index_problems(body, ref) == []


def test_a_missing_index_heading_or_project_section_is_caught() -> None:
    """Negative control: a heading dropped from the index, or the Project Workflows section, is reported."""
    body = R.bodies("software-project", "copilot-vscode")["orchestrator"]
    ref = (R.references_dir("software-project", "copilot-vscode") / "orchestrator-workflows.reference.md"
           ).read_text(encoding="utf-8")
    assert any("not the index: Workflow 7: Cleanup" in p
               for p in index_problems(body.replace("### Workflow 7: Cleanup", "### Retired"), ref))
    assert "no Project Workflows section outside the fences" in index_problems(
        body.replace("### Project Workflows (User-Editable)", "### Notes"), ref)


def test_an_unparsed_fence_fails_rather_than_comparing_empty() -> None:
    """Negative control: a reference whose procedures fence does not parse fails the check outright."""
    body = R.bodies("software-project", "copilot-vscode")["orchestrator"]
    ref = (R.references_dir("software-project", "copilot-vscode") / "orchestrator-workflows.reference.md"
           ).read_text(encoding="utf-8")
    with pytest.raises(AssertionError, match="no parseable workflow_procedures fence"):
        index_problems(body, ref.replace("<!-- AGENTTEAMS:END workflow_procedures -->", ""))
