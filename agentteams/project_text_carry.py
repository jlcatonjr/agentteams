"""project_text_carry.py — project text inside a fence the template now owns is carried out, never dropped.

A merge replaces a template-owned fence with the template's body. Two such fences used to hold text a team
may have added by hand:

* the code-hygiene reference's managed region (project rules), handled by
  :func:`agentteams.hygiene_rules.migrate_project_rules`;
* the orchestrator's ``available_workflows`` fence, which became a workflow index whose procedures live in
  ``references/orchestrator-workflows.reference.md``. A hand edit there would otherwise survive only in the
  ``.lost`` side file, and the index tells the orchestrator never to work from a side file. So each paragraph
  of the old body that is neither template text of the index nor of the procedures is copied, verbatim, into
  the user-editable ``### Project Workflows (User-Editable)`` section (created when the file has none), just
  before the fence. The carried lines keep their indentation, so a Goose recipe's block scalar and a Codex
  TOML string stay valid.

Stdlib only.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from agentteams import fence_baseline as _fence_baseline
from agentteams.fences import _extract_fenced_regions
from agentteams.frameworks.registry import FRAMEWORKS
from agentteams.hygiene_rules import HYGIENE_REF_NAME, migrate_project_rules
from agentteams.redteam.workflow_spec import fence_body_span

SID = "available_workflows"
PROJECT_HEADING = "### Project Workflows (User-Editable)"
CARRIED_HEADING = "#### Carried from the replaced workflow section (review: keep what is this project's own)"
_TEMPLATES = Path(__file__).resolve().parent / "templates" / "universal"
_PLACEHOLDER_RE = re.compile(r"\\\{(?:MANUAL:)?[A-Z][A-Z0-9_]*\\\}")


def _norm(line: str) -> str:
    """One line with whitespace collapsed and each framework's agents directory written as ``{agents}``."""
    flat = " ".join(line.split())
    for agents in _agents_dirs():
        flat = flat.replace(agents + "/", "{agents}/")
    return flat


@cache
def _agents_dirs() -> tuple[str, ...]:
    dirs = {cls().get_agents_dir(Path(".")).as_posix() for cls in FRAMEWORKS.values()}
    return tuple(sorted(dirs, key=len, reverse=True))


@cache
def _template_lines() -> tuple[frozenset[str], tuple[re.Pattern[str], ...]]:
    """Every line of the index and procedures templates: literal lines, and patterns for lines with a
    placeholder (which matches any text)."""
    texts = [(_TEMPLATES / "orchestrator.template.md").read_text(encoding="utf-8"),
             (_TEMPLATES / "orchestrator-workflows.reference.template.md").read_text(encoding="utf-8")]
    lines = {_norm(ln.replace("{TEAM_AGENTS_DIR}", "{agents}")) for t in texts for ln in t.splitlines()}
    escaped = {ln: re.escape(ln) for ln in lines if ln}
    literal = frozenset(ln for ln, e in escaped.items() if not _PLACEHOLDER_RE.search(e))
    # A line that is mostly placeholder (``{AGENT_SLUG_LIST}``) would match any text: it proves nothing.
    patterns = tuple(re.compile(_PLACEHOLDER_RE.sub(".*?", e)) for e in escaped.values()
                     if _PLACEHOLDER_RE.search(e) and len(_PLACEHOLDER_RE.sub("", e).replace("\\", "")) >= 12)
    return literal, patterns


def _is_template_line(line: str) -> bool:
    flat = _norm(line)
    literal, patterns = _template_lines()
    return not flat or flat in literal or any(p.fullmatch(flat) for p in patterns)


_SENTENCE_RE = re.compile(r"(?<=[.!?:])\s+")
_MARKER_RE = re.compile(r"^(?:\d+[a-z]?[.)]|[-*+])\s+")


@cache
def _template_corpus() -> str:
    """Both templates flattened, placeholders removed: a rewrapped or re-listed template sentence is found here."""
    texts = [(_TEMPLATES / "orchestrator.template.md").read_text(encoding="utf-8"),
             (_TEMPLATES / "orchestrator-workflows.reference.template.md").read_text(encoding="utf-8")]
    flat = _norm(" ".join(texts).replace("{TEAM_AGENTS_DIR}", "{agents}"))
    return re.sub(r"\{(?:MANUAL:)?[A-Z][A-Z0-9_]*\}", "", flat)


def _is_template_paragraph(paragraph: list[str]) -> bool:
    """Template text, line by line (placeholders resolved) or sentence by sentence (rewrapped or moved)."""
    if all(_is_template_line(ln) for ln in paragraph):
        return True
    corpus = _template_corpus()
    return all(_MARKER_RE.sub("", s) in corpus for s in _SENTENCE_RE.split(_norm(" ".join(paragraph))) if s)


def _paragraphs(body: str) -> list[list[str]]:
    out: list[list[str]] = [[]]
    for line in body.splitlines():
        if line.strip():
            out[-1].append(line)
        elif out[-1]:
            out.append([])
    return [p for p in out if p]


def carry_workflow_edits(old_text: str, merged_text: str,
                         baseline: dict[str, str] | None) -> tuple[str, list[str]]:
    """Copy hand-written paragraphs of a replaced ``available_workflows`` fence into Project Workflows.

    Args:
        old_text: The orchestrator file before the merge.
        merged_text: The merge result.
        baseline: This file's fence digests from the build log (:mod:`agentteams.fence_baseline`), or None.

    Returns:
        ``(merged_text, notices)``. Nothing changes when the fence was not replaced, when the build log proves
        the old block unedited, or when every old paragraph is template text.

    Raises:
        Nothing.
    """
    old_span, new_span = fence_body_span(old_text, SID), fence_body_span(merged_text, SID)
    if old_span is None or new_span is None or old_text[slice(*old_span)] == merged_text[slice(*new_span)]:
        return merged_text, []
    regions = _extract_fenced_regions(old_text)
    if isinstance(regions, dict) and _fence_baseline.is_unedited(baseline, SID, regions.get(SID, "")):
        return merged_text, []
    carried = [p for p in _paragraphs(old_text[slice(*old_span)]) if not _is_template_paragraph(p)]
    if not carried:
        return merged_text, []
    start = merged_text.rfind("\n", 0, new_span[0] - 1) + 1  # the BEGIN line
    line = merged_text[start:new_span[0]]
    indent = line[: len(line) - len(line.lstrip())]
    block = ""
    if PROJECT_HEADING not in merged_text:
        block += (f"{indent}{PROJECT_HEADING}\n\n{indent}> ⚙️ **USER-EDITABLE** — this project's own workflows. "
                  "Outside every fence: `--update` never overwrites it.\n\n")
    block += f"{indent}{CARRIED_HEADING}\n\n" + "\n\n".join("\n".join(p) for p in carried) + "\n\n"
    notices = [f"carried {len(carried)} paragraph(s) from the replaced workflow section into '{PROJECT_HEADING}', "
               "verbatim: the section is now a template-owned index, and the orchestrator never works from a "
               "side file. Review them: keep what is this project's own, delete old template wording."]
    return merged_text[:start] + block + merged_text[start:], notices + _scan_flags(carried)


def _scan_flags(paragraphs: list[list[str]]) -> list[str]:
    """High-severity injection/secret findings in the carried text (reported; the text is kept)."""
    from agentteams.scan import scan_content

    found = {f.message for p in paragraphs for f in scan_content("\n".join(p), "orchestrator") if f.severity == "high"}
    return [f"carried workflow text: {m}" for m in sorted(found)]


def carry_project_text(rel_path: str, old_text: str, merged_text: str,
                       baseline: dict[str, str] | None) -> tuple[str, list[str]]:
    """Carry project text out of the template-owned fences of *rel_path* (see the module docstring).

    Args:
        rel_path: The output-relative path being merged.
        old_text: The file before the merge.
        merged_text: The merge result.
        baseline: This file's fence digests from the build log, or None.

    Returns:
        ``(merged_text, notices)``.

    Raises:
        Nothing.
    """
    if rel_path.endswith(HYGIENE_REF_NAME):
        return migrate_project_rules(old_text, merged_text)
    if Path(rel_path).name.split(".")[0] == "orchestrator":
        return carry_workflow_edits(old_text, merged_text, baseline)
    return merged_text, []


__all__ = ["PROJECT_HEADING", "carry_project_text", "carry_workflow_edits"]
