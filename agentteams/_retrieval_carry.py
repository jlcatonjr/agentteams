"""_retrieval_carry.py — carry project-added content out of replaced retrieval reference ``content`` fences.

When ``brief`` declares ``retrieval_integration``, ``retrieval-integration.reference.md`` and
``retrieval-trigger-contract.reference.md`` are brief-authoritative, so ``--update --merge``
replaces their ``content`` fence on every brief update. Hand-added project text inside ``content``
would otherwise land only in the ``.lost.content`` sidecar.

Three baseline-gated modes (matching F9-B design):

* **Unedited on-disk fence** (``fence_baseline`` matches): carry nothing; replace cleanly.
* **Edited on-disk fence** (``fence_baseline`` present and mismatches): extract added
  non-template / non-fresh paragraphs into ``## Project-Specific Retrieval Notes`` outside
  the fence.
* **No baseline** (``fence_baseline`` is ``None`` or lacks ``content``, including
  ``--no-backup`` and legacy pre-baseline files): carry only sections under non-canonical
  headings, so stale inferred contracts under canonical headings are still replaced cleanly.

Security Condition 4: candidate text is scanned with :func:`agentteams.scan.scan_content` under
the non-module-owned filename ``"retrieval-reference"`` (strict mode, no doc exemptions). Any
high-severity finding refuses carrying into ``## Project-Specific Retrieval Notes``, writes the
old ``content`` body directly to ``.lost.content`` when ``backup_path`` is set (even if no
shrink occurred), and returns an error naming only the finding category and sidecar path.

Stdlib only.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

from agentteams import fence_baseline as _fence_baseline
from agentteams.fences import _BRIEF_DERIVED_FILES, _write_lost_fence_sidecars
from agentteams.project_text_carry import (
    LIMITS,
    _MARKER_RE as _LIST_MARKER_RE,
    _SENTENCE_RE,
    _paragraphs,
    fence_span,
)
from agentteams.user_regions import RETRIEVAL_NOTES_HEADING, find_region

SID = "content"
CARRIED_HEADING = "### Carried from the replaced retrieval section (review: keep what is this project's own)"
_SCAN_FILENAME = "retrieval-reference"
_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates" / "universal"
_TEMPLATE_FILES: dict[str, str] = {
    "retrieval-integration.reference.md": "retrieval-integration.reference.template.md",
    "retrieval-trigger-contract.reference.md": "retrieval-trigger-contract.reference.template.md",
}
_DEFAULT_EMPTY_LINES: frozenset[str] = frozenset({
    "No retrieval query entrypoints declared.",
    "No retrieval maintenance entrypoints declared.",
    "No retrieval source-of-truth declared.",
})
_PLACEHOLDER_RE = re.compile(r"\\\{[A-Z][A-Z0-9_]*\\\}")
_RAW_PLACEHOLDER_RE = re.compile(r"\{[A-Z][A-Z0-9_]*\}")
_MD_HEADING_RE = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*$")
_CODE_FENCE_RE = re.compile(r"^\s*(?:```|~~~)")
_NOTES_HEADING_RE = re.compile(r"^\s*##\s+Project-Specific\s+Retrieval\s+Notes\s*$", re.IGNORECASE)
_MANAGED_MARKER_RE = re.compile(r"AGENTTEAMS[-A-Z]*:(?:BEGIN|END)")


def _norm(line: str) -> str:
    """Collapse whitespace on one line for template/fresh comparison."""
    return " ".join(line.split())


def _heading_key(level: int, title: str) -> str:
    """Normalize a markdown heading into ``<level>:<collapsed-lowercase-title>``."""
    return f"{level}:{' '.join(title.split()).casefold()}"


@cache
def _template_fenced_body(template_name: str) -> str:
    """Return the ``content`` fence body of *template_name*."""
    text = (_TEMPLATES_DIR / template_name).read_text(encoding="utf-8")
    span = fence_span(text, SID)
    if span is None:
        return text
    return text[span.body_start:span.body_end]


@cache
def _template_spec(
    template_name: str,
) -> tuple[
    frozenset[str],
    tuple[re.Pattern[str], ...],
    str,
    frozenset[str],
    frozenset[tuple[str | None, str]],
]:
    """Precompute literal lines, placeholder patterns, flattened corpus, and canonical headings."""
    body = _template_fenced_body(template_name)
    raw_lines = {_norm(ln) for ln in body.splitlines() if ln.strip()} | _DEFAULT_EMPTY_LINES
    escaped = {ln: re.escape(ln) for ln in raw_lines}
    literal = frozenset(ln for ln, esc in escaped.items() if not _PLACEHOLDER_RE.search(esc))
    patterns = tuple(
        re.compile(_PLACEHOLDER_RE.sub(".*?", esc))
        for esc in escaped.values()
        if _PLACEHOLDER_RE.search(esc) and len(_PLACEHOLDER_RE.sub("", esc).replace("\\", "")) >= 7
    )
    corpus = _RAW_PLACEHOLDER_RE.sub("", _norm(body))
    headings, sub_headings = _extract_headings(body)
    return literal, patterns, corpus, headings, sub_headings


def _extract_headings(text: str) -> tuple[frozenset[str], frozenset[tuple[str | None, str]]]:
    """Return canonical top-level (``level <= 2``) headings and ``(parent_h2, sub)`` pairs."""
    top: set[str] = set()
    subs: set[tuple[str | None, str]] = set()
    current_h2: str | None = None
    in_code = False
    for line in text.splitlines():
        if _CODE_FENCE_RE.match(line):
            in_code = not in_code
            continue
        if in_code:
            continue
        m = _MD_HEADING_RE.match(line)
        if not m:
            continue
        level = len(m.group(1))
        key = _heading_key(level, m.group(2))
        if level <= 2:
            top.add(key)
            current_h2 = key if level == 2 else None
        else:
            subs.add((current_h2, key))
    return frozenset(top), frozenset(subs)


def _strip_duplicate_notes_heading(lines: list[str]) -> list[str]:
    """Remove any embedded ``## Project-Specific Retrieval Notes`` heading and its generated banner."""
    out: list[str] = []
    in_code = False
    after_heading = False
    in_banner = False
    for line in lines:
        if _CODE_FENCE_RE.match(line):
            in_code = not in_code
            after_heading = in_banner = False
            out.append(line)
            continue
        if not in_code and _NOTES_HEADING_RE.match(line):
            after_heading = True
            in_banner = False
            continue
        if in_banner:
            if line.lstrip().startswith(">"):
                continue
            in_banner = False
            if not line.strip():
                continue
        elif after_heading:
            if not line.strip():
                continue
            if line.lstrip().startswith(">") and "USER-EDITABLE" in line:
                after_heading = False
                in_banner = True
                continue
            after_heading = False
        out.append(line)
    return out


def _is_template_or_fresh_line(
    line: str,
    literal: frozenset[str],
    patterns: tuple[re.Pattern[str], ...],
    fresh_lines: frozenset[str],
) -> bool:
    """True when *line* matches template boilerplate, a template placeholder line, or the fresh render."""
    flat = _norm(line)
    return (
        not flat
        or flat in literal
        or flat in fresh_lines
        or any(p.fullmatch(flat) for p in patterns)
    )


def _extract_edited_paragraphs(old_body: str, new_body: str, template_name: str) -> list[str]:
    """Extract non-template, non-fresh paragraphs when baseline proves user edits."""
    literal, patterns, template_corpus, _, _ = _template_spec(template_name)
    fresh_lines = frozenset(_norm(ln) for ln in new_body.splitlines() if ln.strip())
    corpus = f"{template_corpus} {_norm(new_body)}"
    cleaned = "\n".join(_strip_duplicate_notes_heading(old_body.splitlines()))
    kept: list[str] = []
    for para in _paragraphs(cleaned):
        if all(_is_template_or_fresh_line(ln, literal, patterns, fresh_lines) for ln in para):
            continue
        sentences = [s for s in _SENTENCE_RE.split(_norm(" ".join(para))) if s]
        if sentences and all(_LIST_MARKER_RE.sub("", s) in corpus for s in sentences):
            continue
        kept.append("\n".join(para))
    return kept


def _extract_non_canonical_sections(old_body: str, template_name: str) -> list[str]:
    """Extract only sections under headings outside the template's canonical heading set."""
    _, _, _, canonical_top, canonical_subs = _template_spec(template_name)
    sections: list[tuple[str | None, list[str]]] = []
    current_heading: str | None = None
    current_lines: list[str] = []
    in_code = False

    for line in old_body.splitlines():
        if _CODE_FENCE_RE.match(line):
            in_code = not in_code
            current_lines.append(line)
            continue
        m = None if in_code else _MD_HEADING_RE.match(line)
        if m:
            sections.append((current_heading, current_lines))
            current_heading = line
            current_lines = [line]
        else:
            current_lines.append(line)
    sections.append((current_heading, current_lines))

    kept: list[str] = []
    current_h2: str | None = None
    for heading_line, sec_lines in sections:
        if heading_line is None:
            continue
        if _NOTES_HEADING_RE.match(heading_line):
            current_h2 = None
            stripped = _strip_duplicate_notes_heading(sec_lines)
            block = "\n".join(stripped).strip()
            if block:
                kept.append(block)
            continue
        m = _MD_HEADING_RE.match(heading_line)
        assert m is not None
        level = len(m.group(1))
        key = _heading_key(level, m.group(2))
        if level <= 2:
            current_h2 = key if level == 2 else None
            if key in canonical_top:
                continue
        elif (current_h2, key) in canonical_subs:
            continue
        block = "\n".join(sec_lines).strip()
        if block:
            kept.append(block)
    return kept


def _scan_high_categories(text: str) -> list[str]:
    """Return sorted high-severity finding categories for *text* under strict non-module-owned scan."""
    from agentteams.scan import scan_content

    categories = {f.category for f in scan_content(text, _SCAN_FILENAME) if f.severity == "high"}
    if _MANAGED_MARKER_RE.search(text):
        categories.add("managed-marker")
    return sorted(categories)


def _append_to_retrieval_notes(merged_text: str, carried_text: str) -> str:
    """Insert *carried_text* into ``## Project-Specific Retrieval Notes`` (creating the section if absent)."""
    carried_block = f"{CARRIED_HEADING}\n\n> {LIMITS}\n\n{carried_text.strip()}\n"
    region = find_region(merged_text, RETRIEVAL_NOTES_HEADING)
    if region is not None:
        _, end, _ = region
        before = merged_text[:end].rstrip("\n")
        after = merged_text[end:]
        suffix = "\n" + after.lstrip("\n") if after.strip() else ""
        return before + "\n\n" + carried_block + suffix
    header = (
        f"{RETRIEVAL_NOTES_HEADING}\n\n"
        "> ⚙️ **USER-EDITABLE** — project-specific retrieval notes and extensions. "
        "This section lies outside every `AGENTTEAMS` fence and is preserved verbatim across "
        f"`agentteams --update --merge`. {LIMITS}\n\n"
    )
    return merged_text.rstrip("\n") + "\n\n" + header + carried_block


def carry_retrieval_edits(
    rel_path: str,
    old_text: str,
    merge_result: Any,
    baseline: Mapping[str, str] | None,
    backup_path: Path | None,
    *,
    output_dir: Path | None = None,
) -> tuple[list[str], list[str]]:
    """Carry user-added text out of a replaced retrieval reference ``content`` fence.

    Runs only when *rel_path* names one of :data:`agentteams.fences._BRIEF_DERIVED_FILES`,
    ``"content"`` was actually replaced in *merge_result*, and ``"content"`` is not in
    ``merge_result.shrink_halted``. Updates ``merge_result.merged_content`` on clean carry.

    Args:
        rel_path: Output-relative path of the merged file.
        old_text: Pre-merge file content on disk.
        merge_result: The :class:`agentteams.fences.MergeResult` for this file.
        baseline: Recorded ``{section_id: sha256}`` baseline for this file, or ``None``.
        backup_path: Run backup directory for ``.lost.content`` recovery on scan refusal, or ``None``.

    Returns:
        ``(notices, errors)`` tuple. On any high-severity scan finding, carrying is refused,
        the old ``content`` body is written to ``.lost.content`` when *backup_path* is set, and
        ``errors`` names only the finding category and sidecar path (never matched text).

    Raises:
        OSError: If a retrieval template file cannot be read.
    """
    filename = Path(rel_path).name
    if filename not in _BRIEF_DERIVED_FILES or filename not in _TEMPLATE_FILES:
        return [], []
    replaced = getattr(merge_result, "sections_replaced", ()) or ()
    halted = getattr(merge_result, "shrink_halted", ()) or ()
    if SID not in replaced or SID in halted:
        return [], []

    old = fence_span(old_text, SID)
    new = fence_span(merge_result.merged_content, SID)
    if old is None or new is None:
        return [], []
    old_body = old_text[old.body_start:old.body_end]
    new_body = merge_result.merged_content[new.body_start:new.body_end]
    if old_body == new_body:
        return [], []

    effective_baseline = baseline
    if (not effective_baseline or SID not in effective_baseline) and output_dir is not None:
        effective_baseline = _fence_baseline.load_for(output_dir).get(rel_path)

    has_recorded_baseline = bool(effective_baseline and effective_baseline.get(SID))
    if has_recorded_baseline and _fence_baseline.is_unedited(effective_baseline, SID, old_text[old.start:old.end]):
        return [], []

    template_name = _TEMPLATE_FILES[filename]
    if has_recorded_baseline:
        chunks = _extract_edited_paragraphs(old_body, new_body, template_name)
    else:
        chunks = _extract_non_canonical_sections(old_body, template_name)
    candidate = "\n\n".join(chunks).strip()
    if not candidate:
        return [], []

    categories = _scan_high_categories(candidate)
    if categories:
        written = (
            _write_lost_fence_sidecars(backup_path, rel_path, {SID: old_body})
            if backup_path is not None
            else {}
        )
        if SID in written:
            where = f"it is only in the side file {written[SID]}"
        elif backup_path is None:
            where = "it was not carried and not saved: this run has no backup dir"
        else:
            where = "it was not carried and not saved: the side file could not be written"
        return [], [
            f"the old {SID} section holds text with a high-severity scan finding ({', '.join(categories)}); "
            f"{where}. Review it before carrying anything by hand."
        ]

    merge_result.merged_content = _append_to_retrieval_notes(merge_result.merged_content, candidate)
    return [
        f"carried {len(chunks)} block(s) from the replaced '{SID}' retrieval section into "
        f"'{RETRIEVAL_NOTES_HEADING}'; review and keep what is this project's own"
    ], []


__all__ = ["CARRIED_HEADING", "SID", "carry_retrieval_edits"]
