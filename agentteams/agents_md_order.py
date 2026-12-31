"""agents_md_order.py — move the governance sections of an existing root ``AGENTS.md`` to the top.

Antigravity reads only the first ``ANTIGRAVITY_BUDGET_BYTES`` bytes of ``AGENTS.md``. A new file puts governance
first, but ``--update --merge`` never reorders a file that exists, so an older file can keep its authorization rules
past that limit, where they are lost without a message. ``--reorder-agents-md`` is the opt-in fix.

* :func:`reorder` moves the fences in :data:`GOVERNANCE_FENCE_IDS` to just after the ownership notice and title, in the
  template's order. No section changes by a byte and everything else keeps its order.
* :func:`verify_reorder` proves that from the two texts alone; nothing is written unless it passes.
* :func:`run_reorder_agents_md` is the command: refusals, reports, diff, backup and write.

Anything the strict fence parser rejects, and any governance fence whose surroundings make a move unsafe (a code block,
an open comment, another tool's marked region, a shared line), is refused with nothing written.

Integrity-pinned (``agentteams/integrity.py``): it rewrites the file that holds every governance rule.
"""

from __future__ import annotations

import difflib
import re
import sys
from pathlib import Path
from typing import NamedTuple

from agentteams.frameworks._agents_md_ownership import (
    ABSENT,
    ANTIGRAVITY_AGENTS_MD_MARKER,
    CODEX_AGENTS_MD_MARKER,
    FENCED,
    FOREIGN,
    GOOSE_AGENTS_MD_MARKER,
    GROK_AGENTS_MD_MARKER,
    NEUTRAL_AGENTS_MD_MARKER,
    UNSAFE,
    _CODE_FENCE_LINE,
    CODEX_WRITE_POLICY_FENCE_ID,
    _inside_code_block,
    classify_agents_md,
)
from agentteams.orphan_fences import backup_and_replace, read_agents_md
from agentteams.project_notes import PROJECT_LAYOUT_SECTION
from agentteams.rules_projection import ANTIGRAVITY_BUDGET_BYTES
from agentteams.unfenced import FENCE_BEGIN_RE, FENCE_END_RE, FenceSpan, validate_fences

REORDER_FLAG = "--reorder-agents-md"
ACCEPT_FLAG = "--accept-truncated-project-rules"

#: The generator-owned governance sections, in the order ``copilot-instructions.template.md`` renders them
#: (``constitutional_rules_baseline`` replaces its unfenced rules list). ``tests/test_agents_md_order.py`` compares
#: this with the template and a fresh render, so the two cannot drift apart.
GOVERNANCE_FENCE_IDS = (
    "constitutional_core",
    "constitutional_rules_baseline",
    "toolchain_group_rule",
    "github_management_rule",
    "dev_merge_rule",
    "managed_merge_rule",
    "session_work_rule",
    "governed_workspace_term",
)

_NOTICE_MARKERS = (GROK_AGENTS_MD_MARKER, ANTIGRAVITY_AGENTS_MD_MARKER, CODEX_AGENTS_MD_MARKER,
                   GOOSE_AGENTS_MD_MARKER, NEUTRAL_AGENTS_MD_MARKER)
#: Any spelling of a marker, so one the strict parser would overlook is refused rather than carried along.
_LOOSE_MARKER_RE = re.compile(r"<!--\s*AGENTTEAMS:(?:BEGIN|END)\s[^>\n]*-->", re.IGNORECASE)
#: Another tool's marked region in the same file (``AGENTTEAMS-BRIDGE``, ``PROJECTED-RULES``, ``CARVEOUTS``, ...).
_REGION_MARKER_RE = re.compile(r"<!--\s*(?!AGENTTEAMS:)([A-Z][A-Z-]*):(BEGIN|END)\b")
_THEMATIC_BREAK_RE = re.compile(r" {0,3}(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})")
_HEADING_RE = re.compile(r" {0,3}(#{1,6})[ \t]+(.+?)[ \t#]*")
_PROJECT_RULES_RE = re.compile(r"(?:Project-Specific Rules|(?:Project )?Constitutional Rules)\b", re.IGNORECASE)
#: Headings the generator writes with nothing of its own under them. Any other bare heading may itself be a rule.
_GENERATED_HEADING_RE = re.compile(
    r"Project Layout|Style Rules|Project-Specific Rules|(?:Project )?Constitutional Rules(?: \(extensions\))?")
#: The notes the generator writes under a user-editable heading, compared whole: a quote line a project adds next to
#: one is the project's text. The first is in ``copilot-instructions.template.md``; a test compares the two.
_GENERATED_NOTES = (
    ("> ⚙️ **USER-EDITABLE** — project-specific rules, overrides, and extensions. This section lies",
     "> outside every `AGENTTEAMS` fence and is preserved verbatim across `agentteams --update --merge`.",
     "> Agent persona files receive an equivalent `## Project-Specific Notes` region automatically from",
     "> `emit`; instruction files do not, so it is declared here. Additions here may extend the",
     "> Constitutional Rules; they may not weaken the Constitutional Core."),
    tuple(PROJECT_LAYOUT_SECTION.strip().splitlines()[2:]),
)


#: The orchestrator-only write policy, natively and as Codex's block in a shared file: rules that narrow what may be done.
_WRITE_POLICY_FENCE_IDS = frozenset({"write_policy", CODEX_WRITE_POLICY_FENCE_ID})


class SectionEnd(NamedTuple):
    """One section that is not governance, and where it ends.

    Attributes:
        name: The fence id, or the heading text.
        end: Byte offset just after its last line of content.
        project_rules: Whether it holds the project's own rules (never true for an empty section).
        guarded: Start and end byte of each line the move may not push past the limit unasked: the write policy, and
            any unfenced text but the generator's own notes and headings (a project can write a rule under any heading).
    """

    name: str
    end: int
    project_rules: bool
    guarded: tuple[tuple[int, int], ...] = ()


class Reordered(NamedTuple):
    """The result of :func:`reorder`.

    Attributes:
        text: The new file text.
        moved: The governance fence ids found, in their new order.
        separated: One line per piece of unfenced text that no longer sits beside a rule it used to touch.
    """

    text: str
    moved: list[str]
    separated: list[str]


def _is_blank(line: str) -> bool:
    return not line.strip()


def _body(line: str) -> str:
    return line.rstrip("\r\n")


def _shown(text: str, limit: int = 60) -> str:
    """*text* safe for a terminal: printable characters only, capped."""
    text = "".join(ch for ch in text.strip() if ch.isprintable())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def _inside_comment(before: str) -> bool:
    """True when *before* ends inside an HTML comment block (one opened by a line starting with ``<!--``)."""
    is_open = False
    for line in before.split("\n"):
        if is_open:
            is_open = "-->" not in line
        elif re.match(r" {0,3}<!--", line):
            is_open = "-->" not in line
    return is_open


def _enclosing_region(text: str, offset: int) -> str | None:
    """The name of another tool's marked region that is open at *offset*, or None."""
    region = None
    for m in _REGION_MARKER_RE.finditer(text, 0, offset):
        if m.group(2) == "BEGIN":
            region = region or m.group(1)
        elif m.group(1) == region:
            region = None
    return region


def movable_fences(text: str) -> list[FenceSpan]:
    """Parse *text*'s fences, refusing any that a move could damage.

    Args:
        text: An ``AGENTS.md`` text.

    Returns:
        Every fence, in document order.

    Raises:
        ValueError: The fences are duplicate, nested or unbalanced; a marker is misspelled or shares its line with
            other text; a fence lies in a Markdown code block; or a governance fence lies in an open HTML comment or
            another tool's marked region.
    """
    spans = validate_fences(text)
    if isinstance(spans, str):
        raise ValueError(f"the AGENTTEAMS fences are malformed ({spans})")
    if len(_LOOSE_MARKER_RE.findall(text)) != 2 * len(spans):
        raise ValueError("an AGENTTEAMS marker is misspelled or quoted inside a fence")
    for span in spans:
        begin, end = _body(text[span.start:span.body_start]), _body(text[span.body_end:span.end])
        if (not FENCE_BEGIN_RE.fullmatch(begin.rstrip(" \t")) or not FENCE_END_RE.fullmatch(end.rstrip(" \t"))
                or (span.start and text[span.start - 1] != "\n")
                or (span.end < len(text) and text[span.end - 1] != "\n")):
            raise ValueError(f"a marker of the {span.sid!r} fence shares its line with other text")
        if _inside_code_block(text[:span.start]) or _inside_code_block(text[:span.body_end]):
            raise ValueError(f"the {span.sid!r} fence is inside a Markdown code block, or leaves one open")
        if span.sid in GOVERNANCE_FENCE_IDS:
            if _inside_comment(text[:span.start]):
                raise ValueError(f"the {span.sid!r} fence follows an HTML comment that is not closed")
            region = _enclosing_region(text, span.start)
            if region:
                raise ValueError(f"the {span.sid!r} fence is inside a {region} block")
    return spans


def _head_end(text: str, limit: int) -> int:
    """Offset just after the ownership notice, the title (with any comment above it) and its intro quote and rule.

    Args:
        text: The file text.
        limit: The first fence's offset; the head never reaches past it.

    Raises:
        ValueError: The ownership notice is not closed before *limit*.
    """
    pos = 1 if text.startswith("\ufeff") else 0
    lead = len(text) - len(text[pos:].lstrip())
    if text.startswith(_NOTICE_MARKERS, lead):
        close = text.find("-->", lead)
        if close < 0 or close >= limit:
            raise ValueError("the ownership notice is not closed")
        newline = text.find("\n", close)
        pos = len(text) if newline < 0 else newline + 1

    def skip(at: int, pattern: str) -> int:
        while at < limit:
            stop = text.find("\n", at, limit)
            stop = limit if stop < 0 else stop + 1
            if not re.fullmatch(pattern, _body(text[at:stop])):
                break
            at = stop
        return at

    pos = skip(pos, r"\s*")
    at = pos
    while text.startswith("<!--", at):  # an older render keeps the template's manifest comment above the title
        close = text.find("-->", at, limit)
        newline = text.find("\n", close, limit) if close >= 0 else -1
        if newline < 0 or text[close + 3:newline].strip():
            break
        at = skip(newline + 1, r"\s*")
    title = skip(at, r"# .*")
    if title == at:
        return pos
    pos = skip(title, r"\s*")
    quote = skip(pos, r" {0,3}>.*")
    after = skip(quote, r"\s*")
    if after > quote or quote == limit:  # a quote that runs on into other text stays with that text
        pos = after
    rule = skip(pos, _THEMATIC_BREAK_RE.pattern)
    return skip(rule, r"\s*") if rule > pos else pos


def reorder(text: str) -> Reordered:
    """Move *text*'s governance sections to the top, in template order.

    Blank lines after a moved section go with it when the text before it already ends in one, so paragraphs on either
    side never run together; where there was none on either side, one is added.

    Args:
        text: An ``AGENTS.md`` text.

    Returns:
        The new text and what moved. Reordering the result again changes nothing.

    Raises:
        ValueError: :func:`movable_fences` refuses *text*, or its ownership notice is not closed.
    """
    spans = movable_fences(text)
    if not any(s.sid in GOVERNANCE_FENCE_IDS for s in spans):
        return Reordered(text, [], [])
    newline = "\r\n" if "\r\n" in text else "\n"
    # A governance section that ends the file without a newline needs one to move; the new last line gives its up.
    borrowed = spans[-1].sid in GOVERNANCE_FENCE_IDS and not text.endswith("\n")
    source = text + newline if borrowed else text
    spans = movable_fences(source) if borrowed else spans

    head_end = _head_end(source, spans[0].start)
    moved: dict[str, str] = {}
    kept = ""  # everything that does not move, in its own order
    separated: list[str] = []
    pos, previous, beside_block = head_end, None, True
    for span in [*spans, None]:
        piece = source[pos:span.start if span else len(source)]
        listed = [ln for ln in piece.splitlines() if not _is_blank(ln) and not _THEMATIC_BREAK_RE.fullmatch(ln)]
        if listed:
            # Only the first text kept still follows a governance section: the one now last in the block.
            stays = beside_block and previous == _last_governance(spans)
            lost = [f"after {previous}"] if previous in GOVERNANCE_FENCE_IDS and not stays else []
            if span and span.sid in GOVERNANCE_FENCE_IDS:
                lost.append(f"before {span.sid}")
            if lost:
                line = source.count("\n", 0, pos + len(piece) - len(piece.lstrip())) + 1
                separated.append(f"line {line}, {len(listed)} line(s), sat {' and '.join(lost)}: {_shown(listed[0])}")
            beside_block = False
        if previous in moved and (not kept or _is_blank(kept.splitlines()[-1])):
            blanks = len(piece) - len(_strip_blank_lines(piece))
            moved[previous] += piece[:blanks]
            piece = piece[blanks:]
        if (piece and kept and not _is_blank(piece.splitlines()[0]) and not _is_blank(kept.splitlines()[-1])
                and not kept.rstrip().endswith("-->")):
            kept += newline  # two paragraphs a moved section used to separate
        kept += piece
        if span is None:
            break
        if span.sid in GOVERNANCE_FENCE_IDS:
            moved[span.sid] = source[span.start:span.end]
        else:
            kept += source[span.start:span.end]
            beside_block = False
        pos, previous = span.end, span.sid

    order = [sid for sid in GOVERNANCE_FENCE_IDS if sid in moved]
    new = source[:head_end] + "".join(moved[sid] for sid in order) + kept
    if borrowed:
        if not new.endswith(newline):
            raise ValueError("the file mixes line endings and does not end in one; make them consistent first")
        new = new[:-len(newline)]
    return Reordered(new, order, separated)


def _last_governance(spans: list[FenceSpan]) -> str:
    """The governance section that ends up last: the one directly above the kept text."""
    present = {s.sid for s in spans}
    return [sid for sid in GOVERNANCE_FENCE_IDS if sid in present][-1]


def _strip_blank_lines(text: str) -> str:
    """*text* without its leading blank lines (its first line of content keeps its indent)."""
    lines = text.splitlines(keepends=True)
    while lines and _is_blank(lines[0]) and lines[0].endswith("\n"):  # splitlines also splits on U+2028 and others
        lines.pop(0)
    return "".join(lines)


def verify_reorder(old: str, new: str) -> None:
    """Prove, from the two texts alone, that *new* is *old* with only its governance sections moved up.

    Args:
        old: The text before.
        new: The text after.

    Returns:
        None.

    Raises:
        ValueError: A section was added, lost or changed; the governance sections are not together, first and in
            template order; the text before them is not *old*'s own opening; or the other text changed or lost its
            order. Blank lines count too: those after a moved section may go with it, and one is added exactly where
            text would otherwise run on into text a moved section kept apart. Any other blank line is refused.
    """
    old_spans, new_spans = movable_fences(old), movable_fences(new)
    old_blocks = {s.sid: _body(old[s.start:s.end]) for s in old_spans}
    new_blocks = {s.sid: _body(new[s.start:s.end]) for s in new_spans}
    if old_blocks != new_blocks:
        raise ValueError("a section was added, lost or changed")
    order = [sid for sid in GOVERNANCE_FENCE_IDS if sid in old_blocks]
    if [s.sid for s in new_spans[:len(order)]] != order:
        raise ValueError("the governance sections are not first and in template order")
    for left, right in zip(new_spans[:len(order)], new_spans[1:len(order)], strict=False):
        if new[left.end:right.start].strip():
            raise ValueError("text remains between the governance sections")
    if not order:
        if old != new:
            raise ValueError("there was nothing to move, but the text changed")
        return
    head = old[:_head_end(old, old_spans[0].start)]
    if new[:new_spans[0].start] != head:
        raise ValueError("the text before the governance sections is not the file's own opening")

    def rest(text: str, spans: list[FenceSpan]) -> list[str]:
        out, pos = "", 0
        for s in spans:
            if s.sid in GOVERNANCE_FENCE_IDS:
                out, pos = out + text[pos:s.start], s.end
        return [_body(ln) for ln in (out + text[pos:]).splitlines(keepends=True) if not _is_blank(ln)]

    if rest(old, old_spans) != rest(new, new_spans):
        raise ValueError("text outside the governance sections changed or lost its order")
    # A governance section that ended the file without a newline took one from the line that is last now.
    lent = old_spans[-1].sid in GOVERNANCE_FENCE_IDS and not old.endswith("\n")
    newline = "\r\n" if "\r\n" in old else "\n"
    final = newline if lent else ""
    if new + final != _expected(old + final, len(head), order, newline):
        raise ValueError("blank lines were lost, moved or added other than where the move adds one")


def _expected(old: str, head: int, order: list[str], newline: str) -> str:
    """The one text a move of *old*'s governance sections may give, blank lines included.

    Works piece by piece from *old* alone. The blank lines after a moved section go with it only when the text kept so
    far is empty or ends in one; a blank line is added only where two pieces would otherwise touch.
    """
    spans = movable_fences(old)
    moved, kept = {}, old[head:spans[0].start]
    for span, following in zip(spans, [*spans[1:], None], strict=True):
        gap = old[span.end:following.start if following else len(old)]
        if span.sid not in order:
            kept += old[span.start:span.end] + gap
            continue
        text = _strip_blank_lines(gap)
        blanks = gap[:len(gap) - len(text)]
        open_paragraph = bool(kept) and not _is_blank(kept.splitlines()[-1])
        moved[span.sid] = old[span.start:span.end] + ("" if open_paragraph else blanks)
        if open_paragraph:
            runs_on = not blanks and text and not _is_blank(text.splitlines()[0])
            kept += newline if runs_on and not kept.rstrip().endswith("-->") else blanks
        kept += text
    return old[:head] + "".join(moved[sid] for sid in order) + kept


def governance_ends(text: str) -> list[tuple[str, int]]:
    """Where each governance section of *text* ends.

    Args:
        text: An ``AGENTS.md`` text whose fences parse.

    Returns:
        ``(fence_id, end_byte)`` in document order; the line ending after the END marker is not counted.

    Raises:
        ValueError: The fences are malformed.
    """
    spans = validate_fences(text)
    if isinstance(spans, str):
        raise ValueError(spans)
    return [(s.sid, len(text[:s.start].encode("utf-8")) + len(_body(text[s.start:s.end]).encode("utf-8")))
            for s in spans if s.sid in GOVERNANCE_FENCE_IDS]


def governance_overruns(text: str) -> list[tuple[str, int]]:
    """The governance sections Antigravity would not read whole.

    Args:
        text: An ``AGENTS.md`` text whose fences parse.

    Returns:
        ``(fence_id, end_byte)`` for each that ends past ``ANTIGRAVITY_BUDGET_BYTES``, in document order.

    Raises:
        ValueError: The fences are malformed.
    """
    return [(sid, end) for sid, end in governance_ends(text) if end > ANTIGRAVITY_BUDGET_BYTES]


def in_place(text: str) -> bool:
    """Whether *text* needs no reorder: governance comes before every other fence, in order, all within the limit.

    Unfenced text between the sections does not matter then. A fresh render has some (the project's own rules heading
    under the baseline); moving it would gain nothing and make ``--check``, which compares bytes, report drift.

    Args:
        text: An ``AGENTS.md`` text.

    Returns:
        True when there is nothing to do, also when there is no governance section.

    Raises:
        ValueError: The fences are malformed.
    """
    spans = validate_fences(text)
    if isinstance(spans, str):
        raise ValueError(spans)
    sids = [s.sid for s in spans]
    order = [sid for sid in GOVERNANCE_FENCE_IDS if sid in sids]
    return sids[:len(order)] == order and not governance_overruns(text)


def sections_past_limit(text: str) -> list[SectionEnd]:
    """Every section that is not governance and ends past ``ANTIGRAVITY_BUDGET_BYTES``.

    An unfenced section runs from its heading to the next heading of its own level or higher (level 1 and 2 headings
    start one, and so does any heading naming the project's rules); text after a fence belongs to the heading above it.
    The unfenced ``Constitutional Rules`` list of an older file counts as project rules: a project may have edited it.

    Args:
        text: An ``AGENTS.md`` text whose fences parse.

    Returns:
        The sections, in document order.

    Raises:
        ValueError: The fences are malformed.
    """
    return sorted((s for s in _sections(text) if s.end > ANTIGRAVITY_BUDGET_BYTES), key=lambda section: section.end)


def _pushed_out(old: str, new: str) -> list[SectionEnd]:
    """The sections of *new*, a reordered *old*, with a guarded line that the move puts, or cuts further, past the limit.

    A line that began past the limit was not read before either, so it does not count. Sections and lines are paired by
    position, not name: the move keeps all other text in order, and headings can repeat.
    """
    return [after for before, after in zip(_sections(old), _sections(new), strict=True)
            if any(start < ANTIGRAVITY_BUDGET_BYTES < new_end and new_end > end
                   for (start, end), (_, new_end) in zip(before.guarded, after.guarded, strict=True))]


def _without_note(lines: list[str]) -> int:
    """How many of *lines*, a section's non-blank lines below its heading, are a note the generator wrote."""
    return next((len(note) for note in _GENERATED_NOTES
                 if tuple(line.rstrip() for line in lines[:len(note)]) == note), 0)


def _sections(text: str) -> list[SectionEnd]:
    """Every section that is not governance, fences first, then unfenced text, each in document order."""
    spans = validate_fences(text)
    if isinstance(spans, str):
        raise ValueError(spans)

    def line_bytes(line: str, at: int) -> tuple[int, int]:
        start = len(text[:at].encode("utf-8"))
        return start, start + len(_body(line).encode("utf-8"))

    found: list[SectionEnd] = []
    for span in spans:
        if span.sid not in GOVERNANCE_FENCE_IDS:
            at, held = span.start, []
            for line in text[span.start:span.end].splitlines(keepends=True):
                if not _is_blank(line):
                    held.append(line_bytes(line, at))
                at += len(line)
            headings = [m for ln in text[span.start:span.end].splitlines() if (m := _HEADING_RE.fullmatch(ln))]
            found.append(SectionEnd(span.sid, held[-1][1], any(_PROJECT_RULES_RE.match(m.group(2)) for m in headings),
                                    tuple(held) if span.sid in _WRITE_POLICY_FENCE_IDS else ()))

    title, level, is_rules = "(text before the first heading)", 2, False
    heading_at: tuple[int, int] | None = None
    body: list[str] = []
    places: list[tuple[int, int]] = []

    def close() -> None:
        own = places[_without_note(body):]
        bare = not body and heading_at is not None and not _GENERATED_HEADING_RE.fullmatch(title)
        if heading_at and (own or bare):
            own = [heading_at, *own]
        if body or own:
            found.append(SectionEnd(title, (places or own)[-1][1], is_rules and bool(own), tuple(own)))

    fenced = iter([*spans, None])
    span, opener, pos = next(fenced), None, 0
    for line in text.splitlines(keepends=True):
        at, pos = pos, pos + len(line)
        while span and at >= span.end:
            span = next(fenced)
        if (span and at >= span.start) or _is_blank(line):
            continue
        in_code = opener is not None
        if code := _CODE_FENCE_LINE.fullmatch(_body(line)):
            run, info = code.group(1), code.group(2)
            if opener is None:
                opener = None if run[0] == "`" and "`" in info else run
            elif run.startswith(opener) and not info.strip():
                opener = None
        heading = None if in_code else _HEADING_RE.fullmatch(_body(line))
        if heading:
            depth, name = len(heading.group(1)), heading.group(2)
            rules = _PROJECT_RULES_RE.match(name) is not None
            if rules or depth <= level:
                close()
                title, level, is_rules = name, depth if rules else 2, rules
                heading_at, body, places = line_bytes(line, at), [], []
                continue
        if in_code or not _THEMATIC_BREAK_RE.fullmatch(_body(line)):
            body.append(line)
            places.append(line_bytes(line, at))
    close()
    return found


def _named(ends: list[tuple[str, int]]) -> str:
    return ", ".join(f"{name} ends at byte {end}" for name, end in ends)


def _refusal(old: str, new: str, *, accept_truncated_project_rules: bool) -> str | None:
    """Why *new* may not be written, or None: governance past the limit, then text a project's rules may be in."""
    over = governance_overruns(new)
    if over:
        sizes = {s.sid: len(new[s.start:s.end].encode("utf-8")) for s in movable_fences(new)}
        ours = [sid for sid in GOVERNANCE_FENCE_IDS if sid in sizes]
        opening = len(new[:movable_fences(new)[0].start].encode("utf-8"))
        listed = ", ".join(f"{sid} {sizes[sid]} B" for sid in sorted(ours, key=sizes.__getitem__, reverse=True))
        return (f"the governance sections would still not fit in the first {ANTIGRAVITY_BUDGET_BYTES} bytes "
                f"({_named(over)}). Shorten by at least {over[-1][1] - ANTIGRAVITY_BUDGET_BYTES} bytes: the text above "
                f"them ({opening} B), or the sections ({listed}) by running `agentteams --update --merge` first, which "
                "brings in the template's current, shorter text")
    cut = sorted({*_pushed_out(old, new), *(s for s in sections_past_limit(new) if s.project_rules)}, key=lambda section: section.end)
    if cut and not accept_truncated_project_rules:
        return (f"text that may hold the project's own rules would end past byte {ANTIGRAVITY_BUDGET_BYTES}, where "
                f"Antigravity does not read ({_named([(_shown(s.name), s.end) for s in cut])}), while the permissions "
                "it may narrow stay visible. Shorten the text above it, put the rules in .agents/rules/, or add "
                f"{ACCEPT_FLAG}")
    return None


def _report(old: str, result: Reordered) -> None:
    """Print what moved, what was separated and every section still past the limit."""
    print(f"{REORDER_FLAG}: {', '.join(result.moved)}: in this order, {len(result.moved)} section(s) checked "
          "byte for byte identical; all other text is unchanged and in its own order.")
    if result.separated:
        print("Text that no longer sits beside a rule it was next to (kept, in order, below the governance sections):")
        print("\n".join(f"  - {line}" for line in result.separated))
    _report_past_limit(old, result.text)


def _report_past_limit(old: str, new: str) -> None:
    """Print every section of *new* that ends past the limit, marking those the move put there or cut further."""
    past = sections_past_limit(new)
    if not past:
        return
    cut = _pushed_out(old, new)
    crossed = [after for before, after in zip(_sections(old), _sections(new), strict=True)
               if before.end <= ANTIGRAVITY_BUDGET_BYTES < after.end]
    print(f"Sections that end past byte {ANTIGRAVITY_BUDGET_BYTES}; Antigravity does not read them whole:")
    for section in past:
        notes = ["the project's own rules"] if section.project_rules else []
        if section in crossed:
            notes.append("was within the limit before")
        elif section in cut:
            notes.append("the move cuts off more of it")
        print(f"  - {_shown(section.name)} (ends at byte {section.end}{''.join(f'; {n}' for n in notes)})")


def run_reorder_agents_md(project: str | None, *, dry_run: bool = False,
                          accept_truncated_project_rules: bool = False) -> int:
    """``--reorder-agents-md``: move the governance sections of the project's root ``AGENTS.md`` to the top.

    Args:
        project: The ``--project`` value (else the working directory).
        dry_run: Print the report and the diff; write nothing.
        accept_truncated_project_rules: Write even when project rules would end past the limit, or the
            move would push other unfenced text or the write policy past it.

    Returns:
        0 on success or when there is nothing to do; 1 on any refusal (nothing written).

    Raises:
        Nothing. A refusal is printed to stderr.
    """
    root = Path(project or ".").resolve()
    path = root / "AGENTS.md"
    try:
        text = read_agents_md(path)
        movable_fences(text)  # before the owner check, which calls malformed fences only "unsafe"
        owner = classify_agents_md(path, repo_root=root)
        if owner in (ABSENT, UNSAFE, FOREIGN):
            raise ValueError(f"{path} is not a file agentteams generated ({owner})")
        result = reorder(text)
        if not result.moved:
            if owner == FENCED:
                raise ValueError(f"{path} has no generated notice and no governance section: not agentteams' file")
            print(f"{REORDER_FLAG}: nothing to do: {path} has no governance section.")
            return 0
        if in_place(text):
            print(f"{REORDER_FLAG}: nothing to do: the governance sections of {path} come first, in order, and end "
                  f"within the first {ANTIGRAVITY_BUDGET_BYTES} bytes.")
            _report_past_limit(text, text)
            return 0
        verify_reorder(text, result.text)
        refusal = _refusal(text, result.text, accept_truncated_project_rules=accept_truncated_project_rules)
        if refusal:
            raise ValueError(refusal)
    except ValueError as exc:
        print(f"{REORDER_FLAG}: refused: {exc}; nothing written.", file=sys.stderr)
        return 1
    sys.stdout.writelines(difflib.unified_diff(text.splitlines(keepends=True), result.text.splitlines(keepends=True),
                                               fromfile="a/AGENTS.md", tofile="b/AGENTS.md"))
    print()
    _report(text, result)
    if dry_run:
        print(f"{REORDER_FLAG}: dry run; nothing written.")
        return 0
    try:
        backup = backup_and_replace(root, path, text, result.text, reason="reorder-agents-md")
    except ValueError as exc:
        print(f"{REORDER_FLAG}: refused: {exc}; nothing written.", file=sys.stderr)
        return 1
    print(f"{REORDER_FLAG}: wrote {path} (backup: {backup}).")
    return 0


__all__ = [
    "ACCEPT_FLAG",
    "GOVERNANCE_FENCE_IDS",
    "REORDER_FLAG",
    "Reordered",
    "SectionEnd",
    "governance_ends",
    "governance_overruns",
    "in_place",
    "movable_fences",
    "reorder",
    "run_reorder_agents_md",
    "sections_past_limit",
    "verify_reorder",
]
