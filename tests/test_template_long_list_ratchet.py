"""Agent templates must not grow long lists: catalogues and procedures belong in reference files.

The norm: an agent body holds identity, rule statements, triggers, verdict contracts and an index. A
procedure, catalogue, worked example, rationale or generated snapshot lives in
``references/*.reference.md`` and the body keeps its heading and one read line.

In an agent template (a ``*.template.md`` with YAML front matter that is not a ``.reference`` template) a
**long block** is any of:

* 12 or more consecutive list items at one level, or 12 or more table data rows;
* a list or table block over 1,500 characters;
* a fenced code block over 800 characters;
* a ``###`` section (to the next heading of level 1-3) over 3,000 characters.

A list or table that *is* an index or a trigger table may stay in a body: put
``<!-- long-list-exempt: index -->`` or ``<!-- long-list-exempt: trigger-table -->`` on the line directly
before it. Code blocks and ``###`` sections cannot be exempted.

:data:`BASELINE` counts today's long blocks per template. A count may only fall: a template over its
baseline fails, a template under it fails until the baseline is lowered, and a template not listed
(including every template added later) has a baseline of zero.
"""

from __future__ import annotations

import re
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "agentteams" / "templates"

MAX_ITEMS = 12
MAX_BLOCK_CHARS = 1_500
MAX_CODE_CHARS = 800
MAX_SECTION_CHARS = 3_000
EXEMPT_RE = re.compile(r"^\s*<!-- long-list-exempt: (?:index|trigger-table) -->\s*$")

#: Long blocks per agent template, measured when this test was written. LOWER as content moves out.
BASELINE: dict[str, int] = {
    "builder/team-builder-copilot-cli.template.md": 1,
    "domain/devops-bloat.template.md": 1,
    "domain/pr-manager.template.md": 1,
    "domain/research-analyst.template.md": 2,
    "domain/vuln-remediation.template.md": 1,
    "universal/adversarial.template.md": 1,
    "universal/agent-updater.template.md": 5,
    "universal/code-hygiene.template.md": 4,
    "universal/conflict-auditor.template.md": 1,
    "universal/git-operations.template.md": 1,
    "universal/navigator.template.md": 1,
    "universal/orchestrator.template.md": 26,
    "universal/repo-liaison.template.md": 1,
    "universal/security.template.md": 9,
}

_ITEM_RE = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+\S")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_TABLE_SEP_RE = re.compile(r"^\s*\|[\s:|-]+\|\s*$")
_HEADING_RE = re.compile(r"^(#{1,6})\s")


def _is_table(line: str) -> bool:
    return line.lstrip().startswith("|")


def _list_block_end(lines: list[str], start: int) -> int:
    """Index after the list block starting at *start*: items, indented continuations, and single blank
    lines that are followed by more of the list."""
    i = start
    while i < len(lines):
        line = lines[i]
        if _ITEM_RE.match(line) or (line.strip() and line[:1].isspace()):
            i += 1
        elif not line.strip() and i + 1 < len(lines) and (
                _ITEM_RE.match(lines[i + 1]) or lines[i + 1][:1].isspace() and lines[i + 1].strip()):
            i += 1
        else:
            break
    return i


def _blank_front_matter_and_comments(lines: list[str]) -> list[str]:
    """Blank the YAML front matter and every HTML comment line (section manifests, fence markers).

    Line numbers are kept. A comment is not body prose: the section manifest is a required structure.
    """
    out = list(lines)
    if out and out[0] == "---":
        end = next((n for n in range(1, len(out)) if out[n] == "---"), 0)
        out[: end + 1] = [""] * (end + 1)
    in_comment = False
    for n, line in enumerate(out):
        stripped = line.strip()
        if in_comment or stripped.startswith("<!--"):
            in_comment = "-->" not in stripped
            out[n] = ""
    return out


def long_blocks(text: str) -> list[str]:
    """Return one description per long block in an agent template's *text* (see the module docstring).

    Args:
        text: The template's full text.

    Returns:
        ``"<kind> at line N: <measure>"`` strings, in file order.
    """
    raw = text.splitlines()
    lines = _blank_front_matter_and_comments(raw)
    found: list[str] = []
    in_code: int | None = None
    code_chars = 0
    i = 0

    def exempt(at: int) -> bool:
        return at > 0 and bool(EXEMPT_RE.match(raw[at - 1]))

    while i < len(lines):
        line = lines[i]
        if _FENCE_RE.match(line):
            if in_code is None:
                in_code, code_chars = i, 0
            else:
                if code_chars > MAX_CODE_CHARS:
                    found.append(f"code block at line {in_code + 1}: {code_chars:,} characters")
                in_code = None
            i += 1
            continue
        if in_code is not None:
            code_chars += len(line) + 1
            i += 1
            continue
        if _is_table(line):
            end = i
            while end < len(lines) and _is_table(lines[end]):
                end += 1
            block = lines[i:end]
            rows = sum(1 for ln in block[2:] if not _TABLE_SEP_RE.match(ln)) if len(block) > 1 and \
                _TABLE_SEP_RE.match(block[1]) else len(block)
            size = sum(len(ln) + 1 for ln in block)
            if (rows >= MAX_ITEMS or size > MAX_BLOCK_CHARS) and not exempt(i):
                found.append(f"table at line {i + 1}: {rows} rows, {size:,} characters")
            i = end
            continue
        if _ITEM_RE.match(line):
            end = _list_block_end(lines, i)
            block = lines[i:end]
            indent = min(len(m.group(1)) for ln in block if (m := _ITEM_RE.match(ln)))
            items = sum(1 for ln in block if (m := _ITEM_RE.match(ln)) and len(m.group(1)) == indent)
            size = sum(len(ln) + 1 for ln in block)
            if (items >= MAX_ITEMS or size > MAX_BLOCK_CHARS) and not exempt(i):
                found.append(f"list at line {i + 1}: {items} items, {size:,} characters")
            i = end
            continue
        i += 1

    section_start: int | None = None
    in_code_s = False
    for n, line in enumerate([*lines, "# end"]):
        if _FENCE_RE.match(line):
            in_code_s = not in_code_s
            continue
        m = None if in_code_s else _HEADING_RE.match(line)
        if m and len(m.group(1)) <= 3:
            if section_start is not None:
                size = sum(len(ln) + 1 for ln in lines[section_start:n])
                if size > MAX_SECTION_CHARS:
                    found.append(f"### section at line {section_start + 1}: {size:,} characters")
            section_start = n if len(m.group(1)) == 3 else None
    return found


def agent_templates() -> list[Path]:
    """Every agent template: a ``*.template.md`` with YAML front matter that is not a reference template."""
    return sorted(p for p in TEMPLATES.rglob("*.template.md")
                  if not p.name.endswith(".reference.template.md")
                  and p.read_text(encoding="utf-8").startswith("---\n"))


def _counts() -> dict[str, int]:
    out = {}
    for path in agent_templates():
        n = len(long_blocks(path.read_text(encoding="utf-8")))
        if n:
            out[str(path.relative_to(TEMPLATES))] = n
    return out


def test_no_agent_template_gains_a_long_block() -> None:
    counts = _counts()
    grown = {k: (v, BASELINE.get(k, 0)) for k, v in counts.items() if v > BASELINE.get(k, 0)}
    detail = {k: long_blocks((TEMPLATES / k).read_text(encoding="utf-8")) for k in grown}
    assert not grown, (f"agent template(s) over their long-block baseline (now, baseline): {grown}; "
                       f"blocks: {detail}. Move the list to a references/*.reference.md file and leave a "
                       "read line, or mark a genuine index or trigger table exempt.")


def test_the_baseline_is_not_stale() -> None:
    counts = _counts()
    stale = {k: (counts.get(k, 0), v) for k, v in BASELINE.items() if counts.get(k, 0) < v}
    assert not stale, f"BASELINE is above the measured counts (now, baseline): {stale}; lower it."


def test_the_lint_reads_real_agent_templates() -> None:
    names = {p.name for p in agent_templates()}
    assert {"orchestrator.template.md", "security.template.md", "navigator.template.md"} <= names
    assert not any(n.endswith(".reference.template.md") for n in names)


def test_a_twelve_row_table_is_long_and_eleven_is_not() -> None:
    """Negative control: the row threshold, and the exemption marker."""
    def table(rows: int) -> str:
        return "| a | b |\n|---|---|\n" + "".join(f"| r{n} | x |\n" for n in range(rows))
    assert long_blocks(table(MAX_ITEMS)) and not long_blocks(table(MAX_ITEMS - 1))
    assert not long_blocks("<!-- long-list-exempt: trigger-table -->\n" + table(MAX_ITEMS))
    assert long_blocks("<!-- long-list-exempt: because -->\n" + table(MAX_ITEMS))


def test_a_long_list_code_block_and_section_are_caught() -> None:
    """Negative control: each remaining kind, just over and just under its threshold."""
    items = "".join(f"- item {n}\n" for n in range(MAX_ITEMS))
    assert long_blocks(items) and not long_blocks("".join(f"- item {n}\n" for n in range(MAX_ITEMS - 1)))
    assert long_blocks("- " + "x" * MAX_BLOCK_CHARS + "\n")
    assert long_blocks("```\n" + "y" * MAX_CODE_CHARS + "\n```\n")
    assert not long_blocks("```\n" + "y" * (MAX_CODE_CHARS - 10) + "\n```\n")
    assert long_blocks("### S\n\n" + ("z" * 80 + "\n") * 40)
    assert not long_blocks("## S\n\n" + ("z" * 80 + "\n") * 40)
    assert long_blocks("<!-- long-list-exempt: index -->\n```\n" + "y" * 900 + "\n```\n"), "code is never exempt"


def test_a_padded_template_breaks_the_ratchet() -> None:
    """Negative control on a real template: one added 12-item list raises its count above the baseline."""
    path = TEMPLATES / "universal" / "navigator.template.md"
    text = path.read_text(encoding="utf-8")
    padded = text + "\n" + "".join(f"- step {n}\n" for n in range(MAX_ITEMS))
    assert len(long_blocks(padded)) == len(long_blocks(text)) + 1
