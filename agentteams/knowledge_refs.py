"""knowledge_refs.py — the paths an agent file cites, and which part of the file cites them.

Agent files name files in backticks (``references/x.md``), not as Markdown links. The staleness
detector read only Markdown links, so on real teams it had nothing to check (2026-12-02
investigation: 0 Markdown links and 112–213 backticked paths per team). This module is the shared
reader both :mod:`agentteams.stale_detector` and :mod:`agentteams.knowledge_refresh` use.

It also says who owns each line of an agent file, because the remedy differs:

* ``template`` — inside an ``AGENTTEAMS:BEGIN/END`` fence. Re-rendered by ``--update``; an agent
  does not edit it.
* ``learned`` — inside the ``AGENTTEAMS-LEARNED`` block. The agent's own notes.
* ``project`` — under ``## Project-Specific Notes`` or ``## Project-Specific Rules``: the region the
  project and its agents own.
* ``unfenced`` — other prose outside every fence in a Markdown agent file. Kept by every merge,
  but not a region an agent is told to edit.
* ``other`` — front matter, and the structural lines of a recipe or TOML agent.

Pure text: nothing here touches the filesystem.
"""

from __future__ import annotations

import re

__all__ = [
    "LEARNED", "MAX_PATH_LEN", "OTHER", "PROJECT", "SAFE_PATH_RE", "TEMPLATE", "UNFENCED", "InlineRef",
    "classify_lines", "inline_path_refs", "is_safe_path", "normalize",
]

TEMPLATE, LEARNED, PROJECT, UNFENCED, OTHER = "template", "learned", "project", "unfenced", "other"

#: Longest cited path reported. A longer token is not a path anyone meant to cite.
MAX_PATH_LEN = 160
#: The only characters a reported path may contain. Hook output carries paths to an agent, so a
#: path is shown only when it cannot hold prose (no spaces, quotes, brackets or control characters).
SAFE_PATH_RE = re.compile(r"[A-Za-z0-9_.\-/]+")

_FENCE_RE = re.compile(r"^\s*<!-- AGENTTEAMS:(BEGIN|END)\b[^>]*-->")
_HEADING_RE = re.compile(r"^\s*#{1,2} \S")
_LEARNED_BEGIN = "<!-- AGENTTEAMS-LEARNED:BEGIN -->"
_LEARNED_END = "<!-- AGENTTEAMS-LEARNED:END -->"
_NOTES_HEADING_RE = re.compile(r"^\s*## Project-Specific (Notes|Rules)\s*$")
_CODE_FENCE_RE = re.compile(r"^\s*(```|~~~)")
#: A backticked token that looks like a file path: at least one ``/`` and a file extension.
_INLINE_RE = re.compile(r"`((?:\.{1,2}/)*[A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)+\.[A-Za-z0-9]{1,8})`")
_MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s#]+)(?:#[^)\s]*)?\)")
#: Tokens that are placeholders, not citations.
_PLACEHOLDER_RE = re.compile(r"YYYY|XXXX|(^|/)(path/to|your|example|foo|bar)(/|$)|<|>|\{|\}|\*")


class InlineRef:
    """One cited path.

    Attributes:
        path: The path as written (already checked by :func:`is_safe_path`).
        line: 1-based line number.
        region: ``template``, ``learned``, ``project`` or ``unfenced``.
        kind: ``inline`` (backticked) or ``md_link``.
    """

    __slots__ = ("path", "line", "region", "kind")

    def __init__(self, path: str, line: int, region: str, kind: str) -> None:
        self.path, self.line, self.region, self.kind = path, line, region, kind

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"InlineRef({self.path!r}, {self.line}, {self.region!r}, {self.kind!r})"


def is_safe_path(token: str) -> bool:
    """Whether *token* may be reported as a path.

    Args:
        token: A candidate path.

    Returns:
        True when it is short enough and holds only path characters.

    Raises:
        Nothing.
    """
    return 0 < len(token) <= MAX_PATH_LEN and SAFE_PATH_RE.fullmatch(token) is not None


def normalize(token: str) -> str:
    """Return *token* as a clean POSIX relative path (no leading ``./``, no trailing ``/``).

    Args:
        token: A cited path.

    Returns:
        The normalized path; ``..`` segments are kept (the caller resolves them).

    Raises:
        Nothing.
    """
    out = token.strip().rstrip("/")
    while out.startswith("./"):
        out = out[2:]
    return out


def classify_lines(text: str, *, markdown: bool) -> list[str]:
    """Say who owns each line of an agent file.

    Args:
        text: The whole file.
        markdown: True for a Markdown agent file. False for a recipe or TOML agent, where only the
            learned block and the Project-Specific regions count as prose (the rest is structure).

    Returns:
        One of ``template``, ``learned``, ``project``, ``unfenced``, ``other`` per line, in order.

    Raises:
        Nothing.
    """
    lines = text.splitlines()
    out: list[str] = []
    in_fence = in_learned = in_notes = False
    notes_indent = 0
    front = markdown and bool(lines) and lines[0].strip() == "---"
    for i, raw in enumerate(lines):
        stripped = raw.strip()
        if front:
            out.append(OTHER)
            if i > 0 and stripped == "---":
                front = False
            continue
        m = _FENCE_RE.search(raw)
        if m:
            in_fence = m.group(1) == "BEGIN"
            in_notes = False
            out.append(OTHER)
            continue
        if stripped == _LEARNED_BEGIN:
            in_learned = True
            out.append(OTHER)
            continue
        if stripped == _LEARNED_END:
            in_learned = False
            out.append(OTHER)
            continue
        if in_fence:
            out.append(TEMPLATE)
        elif in_learned:
            out.append(LEARNED)
        elif markdown:
            if _NOTES_HEADING_RE.match(raw):
                in_notes = True
            elif in_notes and _HEADING_RE.match(raw):
                in_notes = False  # the next section of the file
            out.append(PROJECT if in_notes else UNFENCED)
        else:
            indent = len(raw) - len(raw.lstrip())
            if _NOTES_HEADING_RE.match(raw):
                in_notes, notes_indent = True, indent
            elif in_notes and (stripped in ("'''", '"""') or (stripped and indent < notes_indent)):
                in_notes = False  # a TOML string terminator, or the end of a YAML block scalar
            out.append(PROJECT if in_notes else OTHER)
    return out


def inline_path_refs(text: str, *, markdown: bool = True) -> list[InlineRef]:
    """Find the paths an agent file cites, with the region that cites each.

    Backticked paths and Markdown link targets are both read. Code blocks, placeholders
    (``YYYY``, ``path/to/…``, anything with ``<``, ``{`` or ``*``), URLs and absolute paths are
    skipped.

    Args:
        text: The whole file.
        markdown: As :func:`classify_lines`.

    Returns:
        The references in document order. A path is listed once per line it appears on.

    Raises:
        Nothing.
    """
    regions = classify_lines(text, markdown=markdown)
    refs: list[InlineRef] = []
    in_code = False
    for i, raw in enumerate(text.splitlines()):
        if _CODE_FENCE_RE.match(raw):
            in_code = not in_code
            continue
        region = regions[i] if i < len(regions) else OTHER
        if in_code or region == OTHER:
            continue
        seen: set[str] = set()
        for kind, rx in (("inline", _INLINE_RE), ("md_link", _MD_LINK_RE)):
            for m in rx.finditer(raw):
                token = normalize(m.group(1))
                if (token in seen or "://" in token or token.startswith(("/", "~", "mailto:"))
                        or _PLACEHOLDER_RE.search(token) or not is_safe_path(token)):
                    continue
                seen.add(token)
                refs.append(InlineRef(token, i + 1, region, kind))
    return refs
