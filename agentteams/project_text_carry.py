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
  TOML string stay valid. A paragraph with a high-severity scan finding (an injection pattern or a secret) is
  not carried. The old body is written to the ``.lost.available_workflows`` side file in the run's backup dir
  (under every shrink policy), and the run fails naming the file and the kind of finding, never the text. With
  no backup dir the text is saved nowhere and the error says so. Clean paragraphs of the same block are still
  carried, under a note saying how many were held back.

Fences are parsed with the merge engine's own parser (:func:`agentteams.unfenced.validate_fences`); a file
whose fences do not parse carries nothing.

Stdlib only.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from typing import Any

from agentteams import fence_baseline as _fence_baseline
from agentteams.frameworks.registry import FRAMEWORKS
from agentteams.fences import _write_lost_fence_sidecars
from agentteams.hygiene_rules import HYGIENE_REF_NAME, migrate_project_rules
from agentteams.unfenced import FenceSpan, validate_fences

SID = "available_workflows"
PROJECT_HEADING = "### Project Workflows (User-Editable)"
CARRIED_HEADING = "#### Carried from the replaced workflow section (review: keep what is this project's own)"
#: Stated under both headings: what text in a user-editable section may and may not do.
LIMITS = ("It may extend the rules; it cannot weaken the Constitutional Core, the Invariant Core or the body's "
          "gates, and a grant or relaxation in it is a finding.")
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


def fence_span(text: str, sid: str) -> FenceSpan | None:
    """Return fence *sid* of *text* as the merge engine parses it, or None.

    Args:
        text: A file's text.
        sid: The section id.

    Returns:
        The fence's :class:`~agentteams.unfenced.FenceSpan`, or None when it is absent or the file's fences do
        not parse (an unclosed, nested, mismatched or duplicated fence).

    Raises:
        Nothing.
    """
    spans = validate_fences(text, orphan_end="ignore")
    return None if isinstance(spans, str) else next((s for s in spans if s.sid == sid), None)


def carry_workflow_edits(old_text: str, merged_text: str,
                         baseline: dict[str, str] | None) -> tuple[str, list[str], list[str]]:
    """Copy hand-written paragraphs of a replaced ``available_workflows`` fence into Project Workflows.

    Args:
        old_text: The orchestrator file before the merge.
        merged_text: The merge result.
        baseline: This file's fence digests from the build log (:mod:`agentteams.fence_baseline`), or None.

    Returns:
        ``(merged_text, notices, refused)``. Nothing changes when the fence is absent or unparseable in either
        text, was not replaced, is proved unedited by the build log, or holds only template text. ``refused``
        names the kind (``injection``, ``credential``) of each high-severity scan finding in a paragraph that
        was therefore left out; the carried-text note and the notice say how many were left out.

    Raises:
        OSError: When the orchestrator or procedures template cannot be read.
    """
    old, new = fence_span(old_text, SID), fence_span(merged_text, SID)
    if (old is None or new is None
            or old_text[old.body_start:old.body_end] == merged_text[new.body_start:new.body_end]):
        return merged_text, [], []
    if _fence_baseline.is_unedited(baseline, SID, old_text[old.start:old.end]):
        return merged_text, [], []
    edited = [p for p in _paragraphs(old_text[old.body_start:old.body_end]) if not _is_template_paragraph(p)]
    findings = {i: _scan_flags(p) for i, p in enumerate(edited)}
    carried = [p for i, p in enumerate(edited) if not findings[i]]
    refused = sorted({f for fs in findings.values() for f in fs})
    held = len(edited) - len(carried)
    if not carried:
        return merged_text, [], refused
    line = merged_text[new.start:new.body_start]
    indent = line[: len(line) - len(line.lstrip())]
    block = ""
    if PROJECT_HEADING not in merged_text:
        block += (f"{indent}{PROJECT_HEADING}\n\n{indent}> ⚙️ **USER-EDITABLE** — this project's own workflows. "
                  f"Outside every fence: `--update` never overwrites it. {LIMITS}\n\n")
    note = (f" {held} paragraph(s) of the same section were held back (scan finding) and are not here; the text "
            "below may refer to them." if held else "")
    block += (f"{indent}{CARRIED_HEADING}\n\n{indent}> {LIMITS}{note}\n\n"
              + "\n\n".join("\n".join(p) for p in carried) + "\n\n")
    notices = [f"carried {len(carried)} paragraph(s) from the replaced workflow section into '{PROJECT_HEADING}', "
               "verbatim: the section is now a template-owned index, and the orchestrator never works from a "
               "side file. Review them: keep what is this project's own, delete old template wording."
               + (f" {held} paragraph(s) were held back; the carried text may refer to them." if held else "")]
    return merged_text[:new.start] + block + merged_text[new.start:], notices, refused


def _scan_flags(paragraph: list[str]) -> list[str]:
    """The kinds of the scanner's high-severity findings in one paragraph (a kind, never the matched text)."""
    from agentteams.scan import scan_content

    return sorted({f.category for f in scan_content("\n".join(paragraph), "orchestrator") if f.severity == "high"})


def carry_project_text(rel_path: str, old_text: str, merge_result: Any, baseline: dict[str, str] | None,
                       backup_path: Path | None) -> tuple[list[str], list[str]]:
    """Carry project text out of the template-owned fences of *rel_path* (see the module docstring).

    Updates ``merge_result.merged_content`` and nothing else on it. When a paragraph is held back, it writes the
    old ``available_workflows`` body to the ``.lost`` side file in *backup_path* itself, so the side file exists
    under every shrink policy; other fences' lost bodies are left to the merge's own side-file writer.

    Args:
        rel_path: The output-relative path being merged.
        old_text: The file before the merge.
        merge_result: The file's :class:`agentteams.fences.MergeResult`.
        baseline: This file's fence digests from the build log, or None.
        backup_path: The run's backup dir, or None (``--no-backup``).

    Returns:
        ``(notices, errors)``; a non-empty ``errors`` must fail the run. An error names the kind of finding and
        where the text was saved, never the text.

    Raises:
        OSError: When a template the comparison reads cannot be read.
    """
    if rel_path.endswith(HYGIENE_REF_NAME):
        merge_result.merged_content, notices = migrate_project_rules(old_text, merge_result.merged_content)
        return notices, []
    if Path(rel_path).name.split(".")[0] != "orchestrator":
        return [], []
    merge_result.merged_content, notices, refused = carry_workflow_edits(old_text, merge_result.merged_content, baseline)
    old = fence_span(old_text, SID)
    if not refused or old is None:
        return notices, []
    written = _write_lost_fence_sidecars(backup_path, rel_path, {SID: old_text[old.body_start:old.body_end]}) \
        if backup_path is not None else {}
    where = (f"it is only in the side file {written[SID]}" if SID in written else
             "it was not carried and not saved: this run has no backup dir" if backup_path is None else
             "it was not carried and not saved: the side file could not be written")
    return notices, [f"the old {SID} section holds text with a high-severity scan finding ({', '.join(refused)}); "
                     f"{where}. Review it before carrying anything by hand."]


__all__ = ["LIMITS", "PROJECT_HEADING", "carry_project_text", "carry_workflow_edits", "fence_span"]
