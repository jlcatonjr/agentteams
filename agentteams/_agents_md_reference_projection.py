"""_agents_md_reference_projection.py — reference-mode projection of extra sections into ``AGENTS.md``.

Extends :mod:`agentteams.rules_projection` when ``AGENTS.md`` (or ``AGENTS.override.md``) still exceeds
Codex's 32 KiB ``CODEX_BUDGET_BYTES`` cap after ``## Project-Specific Rules`` switches to ``mode=reference``:

* ``## Project Constitutional Rules (extensions)`` (and unfenced ``## Constitutional Rules``);
* ``## Project Layout``;
* Project-local fenced blocks (e.g. ``cm_*``) whose fence id is neither a template-owned nor
  framework-owned fence.

Each section is projected by reference ONLY when its authoritative full text is verified present in
the primary instruction ``source`` (e.g. ``.claude/CLAUDE.md`` or ``.github/copilot-instructions.md``),
so zero authoritative content is ever lost. Every projected block carries ``source-sha256`` and
``copy-sha256`` tamper checks matching ``PROJECTED-RULES``.

Stdlib only.
"""

from __future__ import annotations

import hashlib
import re

from agentteams.frameworks._agents_md_ownership import FRAMEWORK_OWNED_FENCE_IDS
from agentteams.unfenced import validate_fences
from agentteams.user_regions import skip_banner

#: User-editable headings eligible for reference-mode projection into ``AGENTS.md``.
REFERENCE_SECTION_HEADINGS: tuple[str, ...] = (
    "## Project Constitutional Rules (extensions)",
    "## Project Layout",
)

#: Standard template-owned fence ids (never treated as project-local fences).
_BASE_TEMPLATE_FENCE_IDS: frozenset[str] = frozenset({
    *FRAMEWORK_OWNED_FENCE_IDS,
    "project_overview",
    "directory_structure",
    "output_conventions",
    "agent_team",
    "authority_hierarchy",
    "source_repositories",
    "style_rules",
    "workflow_rules",
    "write_policy",
    "retrieval_integration",
    "post_production_audit",
    "methodology_coverage",
    "work_summary_rules",
    "coordination_rules",
    "plan_rules",
})


def _template_fence_ids() -> frozenset[str]:
    from agentteams.agents_md_order import GOVERNANCE_FENCE_IDS

    return _BASE_TEMPLATE_FENCE_IDS | frozenset(GOVERNANCE_FENCE_IDS)

_SECTION_BLOCK_RE = re.compile(
    r"^(?P<indent>[ \t]*)<!-- PROJECTED-SECTION:BEGIN section=(?P<sec>\S+) source=(?P<src>\S+) "
    r"source-sha256=(?P<ssha>[0-9a-f]{64}) copy-sha256=(?P<csha>[0-9a-f]{64}) mode=reference -->[ \t]*\n"
    r"(?P<body>.*?)^(?P=indent)<!-- PROJECTED-SECTION:END -->[ \t]*\n?",
    re.MULTILINE | re.DOTALL,
)

_MAX_TOC_BYTES = 1200


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _section_span(text: str, heading: str) -> tuple[int, int] | None:
    """Return ``(start, end)`` character offsets of the level-2 section *heading*, or None."""
    m = re.search(rf"^[ \t]*{re.escape(heading)}[ \t]*$", text, re.MULTILINE)
    if m is None:
        return None
    start = m.start()
    rest = text[m.end():]
    # Stop at the next level-1/level-2 heading or AGENTTEAMS fence outside code blocks.
    nxt = re.search(r"^(?:#{1,2}[ \t]+\S|<!--\s*AGENTTEAMS:BEGIN\s)", rest, re.MULTILINE)
    end = m.end() + nxt.start() if nxt is not None else len(text)
    return start, end


def _section_body(text: str, heading: str) -> str | None:
    """Return the user-authored body under *heading* (excluding heading, banner, and projected blocks)."""
    span = _section_span(text, heading)
    if span is None:
        return None
    region = text[span[0]:span[1]]
    lines = _SECTION_BLOCK_RE.sub("", region).splitlines(keepends=True)[1:]
    body = "".join(lines[skip_banner(lines):]).strip("\n")
    return body + "\n" if body.strip() else None


def _reference_block(section_id: str, label: str, source: str, source_body: str) -> str:
    """Build a hash-checked ``PROJECTED-SECTION`` reference block for *section_id*."""
    from agentteams.rules_projection import table_of_contents

    source_sha = _sha(source_body)
    all_titles = table_of_contents(source_body)
    titles, kept = "", 0
    for title in all_titles:
        if len((titles + title).encode("utf-8")) > _MAX_TOC_BYTES:
            titles += f"- … and {len(all_titles) - kept} more (see `{source}`)\n"
            break
        titles += f"- {title}\n"
        kept += 1
    content = (
        f"> **Referenced from `{source}`** (`{label}`) by agentteams. Read `{source}` for the full "
        "authoritative text; this concise reference keeps `AGENTS.md` within Codex's 32 KiB budget.\n"
    )
    if titles:
        content += f"\nSummary:\n\n{titles}"
    begin = (
        f"<!-- PROJECTED-SECTION:BEGIN section={section_id} source={source} "
        f"source-sha256={source_sha} copy-sha256={_sha(content)} mode=reference -->\n"
    )
    return begin + content + "<!-- PROJECTED-SECTION:END -->\n"


def _tampered_existing(region: str) -> bool:
    """Return True if *region* holds a ``PROJECTED-SECTION`` block edited by hand."""
    for m in _SECTION_BLOCK_RE.finditer(region):
        if _sha(m.group("body")) != m.group("csha"):
            return True
    return False


def _replace_heading_section(target: str, heading: str, source: str, source_text: str) -> tuple[str, bool]:
    source_body = _section_body(source_text, heading)
    if source_body is None:
        return target, False
    span = _section_span(target, heading)
    if span is None:
        return target, False
    start, end = span
    region = target[start:end]
    if _tampered_existing(region):
        return target, False
    sec_slug = re.sub(r"[^a-z0-9]+", "_", heading.lstrip("# ").lower()).strip("_")
    block = _reference_block(sec_slug, heading, source, source_body)
    lines = region.splitlines(keepends=True)
    header_end = skip_banner(lines, 1)
    head = "".join(lines[:header_end]).rstrip("\n") + "\n\n"
    replacement = head + block + "\n"
    if replacement == region:
        return target, False
    return target[:start] + replacement + target[end:], True


def _replace_local_fences(target: str, source: str, source_text: str) -> tuple[str, list[str]]:
    src_spans = validate_fences(source_text)
    tgt_spans = validate_fences(target)
    if isinstance(src_spans, str) or isinstance(tgt_spans, str):
        return target, []
    template_ids = _template_fence_ids()
    src_by_id = {
        s.sid: source_text[s.body_start:s.body_end]
        for s in src_spans
        if s.sid not in template_ids
    }
    if not src_by_id:
        return target, []

    projected: list[str] = []
    # Process in reverse offset order so earlier character indices remain valid.
    for s in sorted(tgt_spans, key=lambda sp: sp.start, reverse=True):
        if s.sid not in src_by_id:
            continue
        tgt_body = target[s.body_start:s.body_end]
        if _tampered_existing(tgt_body):
            continue
        src_body = src_by_id[s.sid].strip("\n") + "\n"
        if not src_body.strip():
            continue
        first_heading = ""
        for ln in src_body.splitlines():
            if ln.lstrip().startswith("#"):
                first_heading = ln.strip() + "\n\n"
                break
        block = _reference_block(s.sid, f"fence:{s.sid}", source, src_body)
        new_body = first_heading + block
        if new_body == tgt_body:
            continue
        target = target[:s.body_start] + new_body + target[s.body_end:]
        projected.append(s.sid)
    projected.reverse()
    return target, projected


def project_reference_sections(
    target_text: str,
    *,
    source: str,
    source_text: str,
    budget_bytes: int = 32 * 1024,
) -> tuple[str, list[str]]:
    """Project eligible user-editable sections and project-local fences into *target_text* by reference.

    Runs only when *target_text* exceeds *budget_bytes* or already holds ``PROJECTED-SECTION`` blocks.
    Every projected section is verified present in *source_text* so full authoritative text is preserved.

    Args:
        target_text: Current ``AGENTS.md`` (or ``AGENTS.override.md``) contents.
        source: Project-relative path of the authoritative instruction file (e.g. ``.claude/CLAUDE.md``).
        source_text: Contents of *source*.
        budget_bytes: Target byte budget (defaults to Codex's 32 KiB limit).

    Returns:
        ``(new_text, projected_names)`` — updated text and names of sections converted/refreshed.
    """
    has_existing = "<!-- PROJECTED-SECTION:BEGIN " in target_text
    if len(target_text.encode("utf-8")) <= budget_bytes and not has_existing:
        return target_text, []

    projected: list[str] = []
    text = target_text
    for heading in REFERENCE_SECTION_HEADINGS:
        text, changed = _replace_heading_section(text, heading, source, source_text)
        if changed:
            projected.append(heading.lstrip("# ").strip())

    text, fence_names = _replace_local_fences(text, source, source_text)
    projected.extend(fence_names)
    return text, projected


__all__ = ["REFERENCE_SECTION_HEADINGS", "project_reference_sections"]
