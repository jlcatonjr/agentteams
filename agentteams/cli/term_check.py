"""``agentteams --term-check``: the term-index gate over a team's fenced, generated text (issue #548; beta).

A team opts in by adding a register at ``<agents dir>/terminology/terms.json`` (schema
``agentteams-term-register``; see :mod:`agentteams.term_index`). The gate reads **only text inside
``AGENTTEAMS:BEGIN``/``END`` fences**, so it never flags a user-editable section (Project-Specific Rules
or Notes, carried user regions) and never asks anyone to rewrite governed text. It writes nothing.

The check is live: the register, its scope and discouraged forms. A committed index is not compared
(researchteam's committed-index workflow stays with :func:`agentteams.term_index.check_project`). A document
whose fences are not well formed is not scanned at all and is reported as a ``FENCE`` defect.

CEILING (do not soften): a clean run establishes WELL-FORMED, never
CONSISTENT IN MEANING. Matching finds forms; it cannot tell whether a term is used in its defined sense.

Exit codes: 0 no defect, advisory mode, or nothing checked | 1 at least one defect | 2 usage or I/O error.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from agentteams import term_index as ti
from agentteams.unfenced import FENCE_BEGIN_RE, FENCE_END_RE, validate_fences

#: Every character but a line feed: what blanking replaces with a space, so offsets and line breaks are kept.
_BLANK = re.compile(r"[^\n]")


def fence_scan(text: str) -> tuple[str, str | None]:
    """Keep only the text inside well-formed ``AGENTTEAMS`` fences, as the fence engine reads them.

    Markers follow the fence engine's grammar (``<!-- AGENTTEAMS:BEGIN <sid> v=N -->`` …
    ``<!-- AGENTTEAMS:END <sid> -->``), parsed by :func:`agentteams.unfenced.validate_fences`, the parser the
    merge engine uses. Everything outside a fence, and the marker lines themselves, become spaces of the same
    length, so offsets and line breaks are kept and a blanked line is a paragraph break. When the fences are not
    well formed (an unclosed, nested or mismatched fence, a repeated section id, or an END without a BEGIN)
    **nothing** is kept: a broken marker must never widen the scan into user-editable text. The gate is
    stricter than the merge engine in two ways: it refuses an END outside any fence, and a line carrying both a
    BEGIN and an END marker (the engine ignores the first and reads the second as one marker).

    Args:
        text: A rendered agent file or template, with ``\\n`` line breaks.

    Returns:
        ``(kept, problem)``: the filtered text, and ``None`` or a description of the fence defect.
    """
    spans = validate_fences(text)
    # Split on "\n" only: a "\r" or other break between the two markers does not make them two lines here.
    both = next((n for n, line in enumerate(text.split("\n"), 1)
                 if FENCE_BEGIN_RE.search(line) and FENCE_END_RE.search(line)), None)
    if both and not isinstance(spans, str):
        spans = f"line {both}: a BEGIN and an END marker on one line"
    if isinstance(spans, str):
        return _BLANK.sub(" ", text), spans
    out, pos = [], 0
    for span in spans:
        out += [_BLANK.sub(" ", text[pos:span.body_start]), text[span.body_start:span.body_end]]
        pos = span.body_end
    out.append(_BLANK.sub(" ", text[pos:]))
    return "".join(out), None


def fenced_only(text: str) -> str:
    """The region filter the gate scans with: :func:`fence_scan`'s kept text.

    Args:
        text: A rendered agent file or template.

    Returns:
        The kept text (all blank when the fences are not well formed).
    """
    return fence_scan(text)[0]


#: How agentteams reads a team's register: fenced text only, no reference-list sections, no source check.
#: The generator differs from the module default because the fence filter changes what is indexed. ``/2``: the
#: filter now parses with the merge engine's parser, which can keep different text for the same input; an index
#: built under ``/1+fenced`` is then reported as an advisory REBUILD rather than a STALE hand edit.
TEAM_CONFIG = ti.TermIndexConfig(
    generator="agentteams-term-index/1+fenced/2",
    region_filter=fenced_only,
    rebuild_hint="--term-check checks live; it reads no committed index",
    glossary_hint="Check it: agentteams --term-check <agents dir>.",
)


def _fence_findings(root: Path) -> tuple[list, list]:
    """Documents whose fences are not well formed; each was scanned as empty.

    The finding is a blocking ``FENCE`` defect only in a file that also holds a complete
    ``AGENTTEAMS:BEGIN``/``END`` pair, that is, a generated file whose fences broke. In a file without one
    (a hand-written document quoting a lone marker, say) it is an advisory review: the gate never demands
    an edit to text agentteams does not generate.
    """
    a = ti.load_register(root, TEAM_CONFIG)
    if a.status != ti.OK:
        return [], []
    defects, reviews = [], []
    for rel in ti.documents(root, a.register, TEAM_CONFIG):
        raw = ti.read_document(root / rel, root)
        text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n") if raw else ""
        problem = fence_scan(text)[1]
        if problem:
            ends = {m.group("sid") for m in FENCE_END_RE.finditer(text)}
            generated = any(m.group("sid") in ends for m in FENCE_BEGIN_RE.finditer(text))
            (defects if generated else reviews).append(("FENCE", f"{ti.shown(rel)}: {problem}; the file was not scanned"))
    return defects, reviews


def run_term_check(args: argparse.Namespace) -> int:
    """Run the gate for ``args.term_check`` (a team's agents directory; ``""`` means the working directory).

    The check is always live: a committed term index is not compared (``indexed=False``), and generated
    index files are reported, never trusted.

    Args:
        args: Parsed CLI arguments: ``term_check`` and ``term_check_advisory``.

    Returns:
        The process exit code: 0 no defect, advisory mode, or nothing checked; 1 a defect; 2 an I/O error.
    """
    named = bool(args.term_check)
    root = Path(args.term_check or ".").resolve()
    advisory = bool(getattr(args, "term_check_advisory", False))
    if not root.is_dir():
        print(f"ERROR: --term-check: not a directory: {ti.shown(str(args.term_check))}", file=sys.stderr)
        return 2
    try:
        checked, defects, reviews = ti.check_project(root, TEAM_CONFIG, required=named, indexed=False)
        fence_defects, fence_reviews = _fence_findings(root)
        defects, reviews = fence_defects + defects, fence_reviews + reviews
    except (OSError, ValueError) as exc:  # the I/O boundary: an unreadable file is an environment error
        # The type only: an OSError's text carries an absolute path, and this goes to the hook log (#551 review).
        print(f"ERROR: the term check could not run ({type(exc).__name__}); run it by hand for the detail",
              file=sys.stderr)
        return 2
    tdir = root / TEAM_CONFIG.dir_name
    if checked and any((tdir / n).exists() for n in ("term-index.json", "index", "glossary.md")):
        reviews.append(("INDEX", "committed generated term files (term-index.json, index/, glossary.md) are not "
                                 "compared by --term-check (live check); they may be stale"))
    print("Term-index check (fenced, generated text only; beta)")
    print("NOTE: a clean run establishes WELL-FORMED, not that terms are used in their defined sense.")
    for code, msg in defects:
        print(f"  DEFECT[{code}]".ljust(18) + msg)
    for code, msg in reviews:
        print(f"  NEEDS-REVIEW[{code}]".ljust(23) + msg)
    print(f"---\nDEFECT: {len(defects)}  |  NEEDS-REVIEW: {len(reviews)}")
    if defects:
        if advisory:
            print("ADVISORY MODE (--term-check-advisory): defects found but not blocking (exit 0).")
            return 0
        print("GATE FAILED: see docs_src/api-reference/term-index.md.")
        return 1
    if not checked:
        print(f"NOTHING CHECKED: no term register at {TEAM_CONFIG.dir_name}/terms.json. This is not a pass.")
        return 0
    print("PASS (no DEFECT). NEEDS-REVIEW items are advisory.")
    return 0
