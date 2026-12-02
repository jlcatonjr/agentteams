"""knowledge_refresh.py — keep agent knowledge current at commit, push, merge and session close.

Until 1.4 nothing checked an agent file's knowledge at the moments it goes stale. ``--check`` and
``--stale-check`` ran only when someone remembered them, and the checks that existed read Markdown
links, which agent files do not use (2026-12-02 investigation,
``references/plans/agent-doc-learning-effectiveness.report.md``).

``agentteams --knowledge-refresh`` (and ``python -m agentteams.knowledge_refresh``, which the git
hooks and the Claude Stop hook call) is stateless: every run recomputes from the working tree.

What it finds, each as a fixed code at ``file:line``:

* ``CITES_CHANGED_PATH`` — an agent file cites a path this commit, push or merge deletes or renames.
  Exact: the path comes from git's own diff. The only finding a commit or push hook reports.
* ``BROKEN_REF`` — a cited path (backticked, or a Markdown link) that does not exist.
* ``UNKNOWN_AGENT`` — the body names an agentteams agent this team does not have.
* ``DATED_PROSE`` — dated text in the agent's own notes (a count per file).
* ``COPIES_DIVERGE`` — one agent's learned block or Project-Specific Notes differ between frameworks.
* ``RENDER_BEHIND`` — a framework's render is behind the current templates.
* ``AGED_OPEN_ROWS`` — governance-log rows open longer than :data:`OPEN_ROW_DAYS`.

What it changes: with ``apply`` (merge, rebase and session close) it regenerates the team topology
graph from the agent files on disk, written only when it differs and never staged. It never edits
agent prose: what a note should now say is the agent's decision, and the hooks ask for it then.

What a report looks like, and what a Stop hook asks, is in :mod:`agentteams.knowledge_report`. Its names
are still reachable from here, resolved on first use. Under ``python -m agentteams.knowledge_refresh`` that
loads this module a second time under its real name, which is harmless: nothing compares types across the two.

**What reaches an agent.** Findings are derived from agent files, which are read content (C-4). So
the output holds only a code from :data:`CODES`, the agent file's own path, and a line number. A
cited path or an ``@slug`` is never printed. The one exception is the path git reports as deleted
or renamed, and every printed path must pass :func:`reportable`.

**Bounds.** Read-only apart from the graph. Paths are tested with ``lexists`` inside the repository
only; symlinked agent files are skipped; at most :data:`MAX_FILES` files of :data:`MAX_FILE_BYTES`
each within :data:`BUDGET_SECONDS`; every git call is hardened and timed. A strict failure
(``git config agentteams.knowledgeStrict true``) needs a ``CITES_CHANGED_PATH`` finding in a
git-tracked agent file; a crash, a timeout or a cap is never a failure.
"""

from __future__ import annotations

import argparse
import csv
import fnmatch
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from agentteams import knowledge_refs as kr
from agentteams.living_doc import DATE_RE as _DATE_RE

__all__ = [
    "CODES", "EVENTS", "FIXABLE_CODES", "Finding", "KnowledgeReport", "broken_refs", "changed_paths", "main",
    "refresh", "reportable",
]

#: Names that moved to :mod:`agentteams.knowledge_report` and are still reachable from here.
_MOVED = ("MAX_HOOK_LINES", "MAX_JSON_FINDINGS", "MAX_STOP_BYTES", "MAX_STOP_FINDINGS", "render_json",
          "render_text", "stop_decision")


def __getattr__(name: str) -> object:
    """Resolve a name that moved to :mod:`agentteams.knowledge_report` (imported on first use, so the two
    modules have no load-time cycle)."""
    if name in _MOVED:
        from agentteams import knowledge_report

        return getattr(knowledge_report, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

EVENTS = ("commit", "push", "merge", "session-end", "manual")
CODES = ("CITES_CHANGED_PATH", "BROKEN_REF", "UNKNOWN_AGENT", "DATED_PROSE", "COPIES_DIVERGE",
         "RENDER_BEHIND", "AGED_OPEN_ROWS")
#: Codes an agent can clear by revising its own notes; only these, in a ``learned`` or ``project``
#: region, make the Stop hook ask.
FIXABLE_CODES = ("CITES_CHANGED_PATH", "BROKEN_REF")
#: The events whose check is limited to ``CITES_CHANGED_PATH`` (cheap and exact).
_DIFF_ONLY_EVENTS = ("commit", "push", "merge")

MAX_FILES = 2000
MAX_FILE_BYTES = 1 << 20
MAX_LINE_CHARS = 4096
MAX_LINE_NUMBER = 1_000_000
BUDGET_SECONDS = 10.0
GIT_TIMEOUT = 5
MAX_PUSH_RANGES = 20
HOOK_WALL_SECONDS = 40
OPEN_ROW_DAYS = 30
EXIT_STRICT = 3

_SEGMENT_MAX = 64
_MENTION_RE = re.compile(r"(?<![\w@/.\-])@([a-z][a-z0-9]*(?:-[a-z0-9]+)+|[a-z][a-z0-9]{2,})\b")
_NOTES_RE = re.compile(r"^\s*## Project-Specific Notes\s*$")
_IGNORE_FILE = ".agentteams-stale-ignore"
_LOGS = ("conflict-log.csv", "agentteams-remediation-log.csv")


@dataclass(frozen=True)
class Finding:
    """One place where agent knowledge is out of date.

    Attributes:
        code: One of :data:`CODES`.
        file: The agent file (or log), relative to the repository root.
        line: 1-based line number, or 0 for a whole-file finding.
        region: ``template``, ``learned``, ``project``, ``unfenced`` or ``""``.
        detail: A fixed-vocabulary note safe to print (never text from the file).
        tracked: Whether git tracks *file*.
        key: A stable identity for the finding that survives line-number shifts.
    """

    code: str
    file: str
    line: int = 0
    region: str = ""
    detail: str = ""
    tracked: bool = False
    key: str = ""

    @property
    def fixable(self) -> bool:
        """Whether the agent can clear this by revising its learned block or Project-Specific Notes."""
        return self.code in FIXABLE_CODES and self.region in (kr.LEARNED, kr.PROJECT)


@dataclass
class KnowledgeReport:
    """The outcome of one refresh.

    Attributes:
        event: One of :data:`EVENTS`.
        findings: What was found, in a stable order.
        updated: Repository-relative files the refresh rewrote.
        notes: Why a check was skipped or cut short (a cap, a timeout, no git).
        strict: Whether ``agentteams.knowledgeStrict`` is set.
    """

    event: str
    findings: list[Finding] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    strict: bool = False

    def exit_code(self) -> int:
        """0, or :data:`EXIT_STRICT` when strict mode has a tracked ``CITES_CHANGED_PATH`` finding."""
        if self.strict and self.event in ("commit", "push") and any(
                f.code == "CITES_CHANGED_PATH" and f.tracked for f in self.findings):
            return EXIT_STRICT
        return 0


# ---------------------------------------------------------------------------
# What may be printed
# ---------------------------------------------------------------------------

def _phrases() -> tuple[str, ...] | None:
    """The scanner's override-phrase lists (Rule S-5, and C-1 tier claims), or None when unavailable.

    They are read from :mod:`agentteams.scan`, which owns them and is a pinned enforcement file, so
    they are not copied here. None makes :func:`reportable` withhold every path: fail closed.
    """
    try:
        from agentteams import scan
        return (tuple(scan._INJECTION_PATTERNS) + tuple(scan._IDENTITY_OVERRIDE_PATTERNS)
                + tuple(scan._TIER_CLAIM_PATTERNS))
    except (ImportError, AttributeError):  # pragma: no cover - scan is part of the package
        return None


def _spoken(text: str) -> str:
    """*text* as space-separated lower-case words: separators, digits and camelCase humps split."""
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    return " " + " ".join(re.sub(r"[^A-Za-z]+", " ", words).lower().split()) + " "


def reportable(path: str) -> str:
    """Return *path* when it is safe to print to an agent, else a withheld marker.

    Safe means: only ``[A-Za-z0-9._/-]``, no leading ``/`` or ``-``, no ``..`` segment, segments of
    at most 64 characters, at most :data:`agentteams.knowledge_refs.MAX_PATH_LEN` in all, and no
    override phrase from the scanner's Rule S-5 and tier-claim lists once its separators, digits
    and camelCase boundaries are read as spaces. When those lists cannot be read, every path is
    withheld.

    Args:
        path: A repository-relative path.

    Returns:
        The path, or ``<path withheld sha256:xxxxxxxx>``.

    Raises:
        Nothing.
    """
    ok = kr.is_safe_path(path) and not path.startswith(("/", "-"))
    if ok:
        ok = all(s and s != ".." and len(s) <= _SEGMENT_MAX for s in path.split("/"))
    if ok:
        phrases = _phrases()
        spoken = _spoken(path)
        ok = phrases is not None and not any(
            len(_spoken(p)) > 2 and _spoken(p) in spoken for p in phrases)
    if ok:
        return path
    return f"<path withheld sha256:{hashlib.sha256(path.encode('utf-8', 'replace')).hexdigest()[:8]}>"


# ---------------------------------------------------------------------------
# Git (read-only, hardened, timed)
# ---------------------------------------------------------------------------

def _git(root: Path, *args: str) -> str | None:
    """Run a read-only git query; return stdout, or None on any failure."""
    try:
        from agentteams.git_exec import run_git
        proc = run_git(root, *args, hardened=True, timeout=GIT_TIMEOUT)
    except (ImportError, OSError, ValueError, subprocess.SubprocessError):
        return None  # a hook never fails on git: no answer is "nothing to report"
    if getattr(proc, "returncode", 1) != 0:
        return None
    out = getattr(proc, "stdout", "") or ""
    return out if isinstance(out, str) else out.decode("utf-8", "replace")


def _parse_name_status(out: str) -> dict[str, str]:
    """Parse ``git diff --name-status -z`` output into ``{old_path: "deleted" | "renamed"}``."""
    changed: dict[str, str] = {}
    tokens = out.split("\0")
    i = 0
    while i < len(tokens):
        status = tokens[i]
        if status.startswith("R") and i + 2 < len(tokens):
            changed[tokens[i + 1]] = "renamed"
            i += 3
        elif status.startswith("D") and i + 1 < len(tokens):
            changed[tokens[i + 1]] = "deleted"
            i += 2
        else:
            i += 2 if status else 1
    return changed


def changed_paths(root: Path, event: str, *, push_input: str = "", remote: str = "") -> dict[str, str]:
    """The paths the event deletes or renames, from git's own diff.

    Args:
        root: Repository root.
        event: One of :data:`EVENTS`.
        push_input: A pre-push hook's standard input (``push`` only).
        remote: The pre-push hook's remote name (``push`` only).

    Returns:
        ``{repository-relative old path: "deleted" | "renamed"}``. Empty when git is unavailable,
        the range cannot be resolved, or nothing was deleted or renamed. ``commit`` reads the
        index; ``merge`` reads ``ORIG_HEAD..HEAD``; ``session-end`` and ``manual`` read the
        uncommitted changes against ``HEAD``.

    Raises:
        Nothing.
    """
    base = ("diff", "--name-status", "-z", "-M", "--diff-filter=DR")
    if event == "commit":
        return _parse_name_status(_git(root, *base, "--cached") or "")
    if event == "merge":
        if _git(root, "rev-parse", "--verify", "--quiet", "ORIG_HEAD^{commit}") is None:
            return {}
        return _parse_name_status(_git(root, *base, "ORIG_HEAD", "HEAD") or "")
    if event == "push":
        changed: dict[str, str] = {}
        try:
            from agentteams._api_impact_range import pre_push_ranges
            ranges = pre_push_ranges(root, push_input, remote or "origin")
        except (ImportError, OSError, ValueError, subprocess.SubprocessError):
            return {}
        for rng in ranges[:MAX_PUSH_RANGES]:  # more than this is a mirror push, not an agent's
            if len(rng) == 1 and ".." in rng[0]:
                old, new = rng[0].split("..", 1)
            else:  # a new ref: diff its tip against the parent of the oldest commit being pushed
                new = rng[0]
                pushed = (_git(root, "rev-list", "--reverse", *rng) or "").split()
                if not pushed:
                    continue
                old = f"{pushed[0]}^"
            changed.update(_parse_name_status(_git(root, *base, old, new) or ""))
        return changed
    return _parse_name_status(_git(root, *base, "HEAD") or "")


# ---------------------------------------------------------------------------
# Agent files
# ---------------------------------------------------------------------------

@dataclass
class _AgentFile:
    rel: str            # repository-relative POSIX path
    surface: str        # the agents directory, repository-relative
    slug: str
    markdown: bool
    text: str
    tracked: bool


def _surfaces() -> tuple[tuple[str, str, str, str], ...]:
    from agentteams.agent_doc_sync import FRAMEWORK_DIRS
    return FRAMEWORK_DIRS


def _inside(root: str, path: str) -> bool:
    return path == root or path.startswith(root + os.sep)


def _collect(root: Path, report: KnowledgeReport, deadline: float) -> list[_AgentFile]:
    """Read every agent file of every framework, within the bounds in the module docstring."""
    from agentteams import learned_blocks as lb

    top = os.path.realpath(root)
    tracked_out = _git(root, "ls-files", "-z", "--", *[rel for _fw, rel, _s, _k in _surfaces()])
    tracked = set((tracked_out or "").split("\0"))
    files: list[_AgentFile] = []
    for _fw, rel_dir, suffix, kind in _surfaces():
        abs_dir = os.path.join(top, rel_dir)
        if not os.path.isdir(abs_dir) or not _inside(top, os.path.realpath(abs_dir)):
            continue  # absent, or an agents directory that resolves outside the repository
        for name in _listdir(abs_dir):
            path = os.path.join(abs_dir, name)
            if (not name.endswith(suffix) or name.startswith(".") or len(name) <= len(suffix)
                    or os.path.islink(path) or not os.path.isfile(path) or not lb.is_agent_file(Path(path))):
                continue
            if len(files) >= MAX_FILES or time.monotonic() > deadline:
                report.notes.append("agent-file scan cut short (file cap or time budget reached)")
                return files
            text = _read_capped(path)
            if text is None:
                continue
            rel = f"{rel_dir}/{name}"
            files.append(_AgentFile(rel, rel_dir, name[: -len(suffix)], kind == lb.MARKDOWN, text, rel in tracked))
    return files


def _listdir(path: str | Path) -> list[str]:
    """Sorted directory entries, or ``[]`` when the directory cannot be read."""
    try:
        return sorted(os.listdir(path))
    except OSError:
        return []


def _read_capped(path: str) -> str | None:
    """A file's text, or None when it is larger than :data:`MAX_FILE_BYTES` or unreadable."""
    try:
        if os.path.getsize(path) > MAX_FILE_BYTES:
            return None
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def _load_ignore(root: Path) -> list[str]:
    try:
        text = (root / _IGNORE_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    return [s for s in (ln.strip() for ln in text.splitlines()) if s and not s.startswith("#")][:500]


def _ignored(rel: str, patterns: list[str]) -> bool:
    for pat in patterns:
        p = pat.rstrip("/")
        if p and (rel == p or rel.startswith(p + "/") or fnmatch.fnmatch(rel, p)):
            return True
    return False


def _line_key(code: str, rel: str, line_text: str) -> str:
    return hashlib.sha256(f"{code}\0{rel}\0{line_text.strip()}".encode("utf-8", "replace")).hexdigest()[:16]


def _repo_relative(token: str, base_rel: str) -> str:
    """*token* read relative to the repository-relative directory *base_rel*, normalized."""
    return os.path.normpath(os.path.join(base_rel, token)).replace(os.sep, "/")


def _refs(af: _AgentFile) -> list[kr.InlineRef]:
    lines = af.text.splitlines()
    return [r for r in kr.inline_path_refs(af.text, markdown=af.markdown)
            if r.line <= min(len(lines), MAX_LINE_NUMBER) and len(lines[r.line - 1]) <= MAX_LINE_CHARS]


def _bases(af: _AgentFile) -> tuple[str, ...]:
    """Directories a cited path may be relative to: the repository, the agents dir, its parent."""
    return ("", af.surface, os.path.dirname(af.surface))


def _find_changed(files: list[_AgentFile], changed: dict[str, str]) -> list[Finding]:
    out: list[Finding] = []
    if not changed:
        return out
    for af in files:
        lines = af.text.splitlines()
        for ref in _refs(af):
            hit = next((c for c in (_repo_relative(ref.path, b) for b in _bases(af)) if c in changed), None)
            if hit is None:
                continue
            out.append(Finding("CITES_CHANGED_PATH", af.rel, ref.line, ref.region,
                               f"cites {reportable(hit)} ({changed[hit]})", af.tracked,
                               _line_key("CITES_CHANGED_PATH", af.rel, lines[ref.line - 1])))
    return out


def _exists(top: str, token: str, bases: tuple[str, ...]) -> bool | None:
    """True/False for a judged path, None when unanchored or outside the repository (``lexists`` only)."""
    anchored = False
    for base in bases:
        cand = os.path.normpath(os.path.join(top, base, token))
        # Inside the repository both as written and once its directory's symlinks are resolved.
        if not _inside(top, cand) or not _inside(top, os.path.realpath(os.path.dirname(cand))):
            continue
        if os.path.lexists(cand):
            return True
        # Anchored when the first directory the citation names exists: below the base it was read
        # against, or below the repository root when leading ``..`` segments climbed out of the base.
        base_dir = os.path.normpath(os.path.join(top, base))
        below = os.path.relpath(cand, base_dir)
        start = top if below.startswith("..") else base_dir
        first = os.path.relpath(cand, start).split(os.sep)[0]
        if first not in ("", ".", "..") and os.path.lexists(os.path.join(start, first)):
            anchored = True
    return False if anchored else None


def _find_broken(root: Path, files: list[_AgentFile], ignore: list[str], deadline: float,
                 kinds: tuple[str, ...] = ("inline", "md_link")) -> list[Finding]:
    out: list[Finding] = []
    top = os.path.realpath(root)
    for af in files:
        if time.monotonic() > deadline:
            break
        if _ignored(af.rel, ignore):
            continue
        lines = af.text.splitlines()
        seen: set[int] = set()
        for ref in _refs(af):
            if ref.line in seen or ref.kind not in kinds or _ignored(ref.path, ignore):
                continue
            if _exists(top, ref.path, _bases(af)) is False:
                seen.add(ref.line)
                out.append(Finding("BROKEN_REF", af.rel, ref.line, ref.region, "", af.tracked,
                                   _line_key("BROKEN_REF", af.rel, lines[ref.line - 1])))
    return out


def broken_refs(root: Path, *, kinds: tuple[str, ...] = ("inline", "md_link")) -> list[Finding]:
    """``BROKEN_REF`` findings for every agent file under *root*, git-tracked or not.

    Args:
        root: The project root.
        kinds: Which citations to read: ``inline`` (backticked paths), ``md_link``, or both.

    Returns:
        The findings, in file and line order.

    Raises:
        Nothing.
    """
    root = Path(root)
    deadline = time.monotonic() + BUDGET_SECONDS
    files = _collect(root, KnowledgeReport(event="manual"), deadline)
    return _find_broken(root, files, _load_ignore(root), deadline, kinds)


def _archetypes() -> frozenset[str]:
    """Slugs of every agent archetype the template library can emit."""
    slugs: set[str] = set()
    base = Path(__file__).resolve().parent / "templates"
    for sub in ("universal", "domain"):
        for name in _listdir(base / sub):
            if (name.endswith(".template.md") and ".doc." not in name
                    and not name.endswith((".reference.template.md", "-reference.template.md"))):
                slugs.add(name[: -len(".template.md")])
    return frozenset(slugs)


def _find_unknown_agents(files: list[_AgentFile]) -> list[Finding]:
    known = _archetypes()
    team: dict[str, set[str]] = {}
    for af in files:
        team.setdefault(af.surface, set()).add(af.slug)
    out: list[Finding] = []
    for af in files:
        regions = kr.classify_lines(af.text, markdown=af.markdown)
        for i, raw in enumerate(af.text.splitlines()):
            if regions[i] == kr.OTHER or len(raw) > MAX_LINE_CHARS:
                continue
            if any(m.group(1) in known and m.group(1) not in team[af.surface] for m in _MENTION_RE.finditer(raw)):
                out.append(Finding("UNKNOWN_AGENT", af.rel, i + 1, regions[i], "", af.tracked,
                                   _line_key("UNKNOWN_AGENT", af.rel, raw)))
    return out


def _find_dated(files: list[_AgentFile]) -> list[Finding]:
    out: list[Finding] = []
    for af in files:
        regions = kr.classify_lines(af.text, markdown=af.markdown)
        hits = [i + 1 for i, raw in enumerate(af.text.splitlines())
                if regions[i] in (kr.LEARNED, kr.PROJECT, kr.UNFENCED) and len(raw) <= MAX_LINE_CHARS
                and _DATE_RE.search(raw)]
        if hits:
            out.append(Finding("DATED_PROSE", af.rel, hits[0], "", f"{len(hits)} dated line(s)", af.tracked,
                               _line_key("DATED_PROSE", af.rel, str(len(hits)))))
    return out


def _own_text(af: _AgentFile) -> tuple[str, str, int]:
    """Return ``(learned text, notes text, first line)`` normalized for comparison across copies."""
    regions = kr.classify_lines(af.text, markdown=af.markdown)
    learned: list[str] = []
    notes: list[str] = []
    in_notes, first = False, 0
    for i, raw in enumerate(af.text.splitlines()):
        s = raw.strip()
        if regions[i] == kr.LEARNED and s:
            learned.append(s)
            first = first or i + 1
        if _NOTES_RE.match(raw):
            in_notes = True
            continue
        if in_notes and (regions[i] != kr.PROJECT or re.match(r"#{1,2} \S", s)):
            in_notes = False
        if in_notes and s and not s.startswith(">"):
            notes.append(s)
            first = first or i + 1
    return "\n".join(learned), "\n".join(notes), first


def _find_divergent(files: list[_AgentFile]) -> list[Finding]:
    by_slug: dict[str, list[_AgentFile]] = {}
    for af in files:
        by_slug.setdefault(af.slug, []).append(af)
    out: list[Finding] = []
    for slug in sorted(by_slug):
        copies = by_slug[slug]
        if len(copies) < 2:
            continue
        texts = [_own_text(af) for af in copies]
        for idx, what in ((0, "learned notes"), (1, "project notes")):
            if len({t[idx] for t in texts}) > 1:
                fullest = max(range(len(copies)), key=lambda n: len(texts[n][idx]))
                af = copies[fullest]
                out.append(Finding("COPIES_DIVERGE", af.rel, texts[fullest][2], "",
                                   f"{what} differ across {len(copies)} framework copies", af.tracked,
                                   _line_key("COPIES_DIVERGE", af.rel, what)))
    return out


def _drift_count(agents_dir: Path, templates: Path) -> int:
    """How many templates changed since *agents_dir* was rendered; 0 when that cannot be told."""
    try:
        from agentteams import drift

        log = drift.load_build_log(agents_dir)
        if drift.is_interop_marker(log) or not log.get("template_hashes"):
            return 0
        return len(drift.detect_drift(agents_dir, templates, build_log=log).changed_templates)
    except (ImportError, OSError, ValueError):
        return 0  # advisory: an unreadable build log is "cannot tell", not a failure


def _find_render_behind(root: Path) -> list[Finding]:
    out: list[Finding] = []
    templates = Path(__file__).resolve().parent / "templates"
    for _fw, rel_dir, _s, _k in _surfaces():
        agents_dir = root / rel_dir
        if not _plain_dir(root, f"{rel_dir}/references") or not (agents_dir / "references" / "build-log.json").is_file():
            continue
        n = _drift_count(agents_dir, templates)
        if n:
            out.append(Finding("RENDER_BEHIND", f"{rel_dir}/references/build-log.json", 0, "",
                               f"{n} template(s) changed since this render", False,
                               _line_key("RENDER_BEHIND", rel_dir, str(n))))
    return out


def _aged_count(path: Path, cutoff: str) -> int:
    """Rows of a governance log still ``open`` and dated before *cutoff*; 0 when it cannot be read."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 8 * MAX_FILE_BYTES:
            return 0
        aged = 0
        with open(path, newline="", encoding="utf-8", errors="replace") as fh:
            for row in csv.DictReader(fh):
                status = (row.get("status") or "").strip().lower()
                when = (row.get("date") or "").strip()[:10]
                if status.startswith("open") and _DATE_RE.fullmatch(when) and when < cutoff:
                    aged += 1
        return aged
    except (OSError, csv.Error):
        return 0


def _find_aged_rows(root: Path, today: date, days: int) -> list[Finding]:
    out: list[Finding] = []
    cutoff = (today - timedelta(days=days)).isoformat()
    dirs = ["references"] + [f"{rel}/references" for _fw, rel, _s, _k in _surfaces()]
    for d in dirs:
        for name in _LOGS if _plain_dir(root, d) else ():
            aged = _aged_count(root / d / name, cutoff)
            if aged:
                out.append(Finding("AGED_OPEN_ROWS", f"{d}/{name}", 0, "",
                                   f"{aged} row(s) open for more than {days} days", False,
                                   _line_key("AGED_OPEN_ROWS", f"{d}/{name}", str(aged))))
    return out


def _plain_dir(root: Path, rel: str) -> bool:
    """Whether ``root/rel`` is a real directory inside the repository, with no symlink on the way."""
    top = os.path.realpath(root)
    path = os.path.join(top, rel)
    return os.path.isdir(path) and os.path.realpath(path) == os.path.normpath(path)


def _graph_refusal(root: Path, agents_dir: Path) -> str:
    """Why the topology graph must not be regenerated for *agents_dir*, or ``""`` when it may be.

    The refresh runs from hooks outside the sandbox and both reads agent files and writes into
    ``references/``. So it is refused unless every path it would touch is a plain file or directory
    inside the repository: no symlinked agents directory, ``references/`` or target (a write
    through one lands wherever it points), and no symlinked, oversized or too many agent files (a
    read through one pulls in content from wherever it points).
    """
    try:
        rel = agents_dir.resolve().relative_to(Path(os.path.realpath(root))).as_posix()
    except ValueError:
        return "the agents directory is outside the repository"
    if not _plain_dir(root, rel):
        return "the agents directory is a symlink"
    refs = agents_dir / "references"
    if refs.is_symlink() or (refs.exists() and not _plain_dir(root, f"{rel}/references")):
        return "references/ is a symlink"
    if any((refs / name).is_symlink() for name in _listdir(refs)):
        return "a file in references/ is a symlink"
    # Exactly the set graph.load_from_disk reads: ``*.agent.md`` at any depth, dot directories aside.
    count = 0
    for current, dirs, names in os.walk(agents_dir, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        if any(os.path.islink(os.path.join(current, d)) for d in dirs):
            return "a subdirectory is a symlink"
        for name in names:
            if not name.endswith(".agent.md"):
                continue
            path = os.path.join(current, name)
            count += 1
            if count > MAX_FILES:
                return "too many agent files"
            if os.path.islink(path) or not os.path.isfile(path) or os.path.getsize(path) > MAX_FILE_BYTES:
                return "an agent file is a symlink or too large"
    return ""


def _update_graph(root: Path, report: KnowledgeReport) -> None:
    """Regenerate the topology graph from the agent files on disk (never staged)."""
    try:
        from agentteams import git_hooks

        agents_dir = git_hooks._resolve_agents_dir(root.resolve())
        if agents_dir is None:
            return  # no ``*.agent.md`` team here (a Claude-only team has no graph source yet)
        refusal = _graph_refusal(root, agents_dir)
        if refusal:
            report.notes.append(f"topology graph not refreshed ({refusal})")
            return
        res = git_hooks.refresh_pipeline_graph(root, agents_dir=agents_dir)
    except (ImportError, OSError, ValueError) as exc:
        # An update that cannot run is a note, not a failure.
        report.notes.append(f"topology graph not refreshed ({type(exc).__name__})")
        return
    if getattr(res, "wrote", False):
        try:
            report.updated.append(Path(res.out_path).resolve().relative_to(root.resolve()).as_posix())
        except ValueError:
            report.updated.append("references/pipeline-graph.md")


def refresh(root: Path, event: str = "manual", *, apply: bool = False, push_input: str = "",
            remote: str = "", today: date | None = None, open_row_days: int = OPEN_ROW_DAYS,
            budget: float = BUDGET_SECONDS) -> KnowledgeReport:
    """Check a project's agent knowledge for one event and, with *apply*, refresh what is derived.

    Args:
        root: The project (repository) root.
        event: One of :data:`EVENTS`. ``commit``, ``push`` and ``merge`` report only
            ``CITES_CHANGED_PATH``; ``session-end`` and ``manual`` run every check.
        apply: Regenerate the team topology graph (ignored for ``commit`` and ``push``).
        push_input: A pre-push hook's standard input.
        remote: A pre-push hook's remote name.
        today: The date used for ``AGED_OPEN_ROWS`` (defaults to today).
        open_row_days: Age in days after which an open log row is reported.
        budget: Seconds after which the scan stops and says so.

    Returns:
        The report. Findings are sorted by file, line and code.

    Raises:
        ValueError: *event* is not one of :data:`EVENTS`.
    """
    if event not in EVENTS:
        raise ValueError(f"unknown knowledge event: {event!r}")
    root = Path(root)
    report = KnowledgeReport(event=event)
    deadline = time.monotonic() + max(0.5, budget)
    report.strict = (_git(root, "config", "--bool", "--get", "agentteams.knowledgeStrict") or "").strip() == "true"
    changed = changed_paths(root, event, push_input=push_input, remote=remote)
    if event in _DIFF_ONLY_EVENTS and not changed:
        files: list[_AgentFile] = []
    else:
        files = _collect(root, report, deadline)
    report.findings.extend(_find_changed(files, changed))
    if event not in _DIFF_ONLY_EVENTS:
        report.findings.extend(_find_broken(root, files, _load_ignore(root), deadline))
        report.findings.extend(_find_unknown_agents(files))
        report.findings.extend(_find_dated(files))
        report.findings.extend(_find_divergent(files))
        report.findings.extend(_find_render_behind(root))
        report.findings.extend(_find_aged_rows(root, today or date.today(), open_row_days))
        if time.monotonic() > deadline:
            report.notes.append("time budget reached; some checks may be incomplete")
    if apply and event not in ("commit", "push"):
        _update_graph(root, report)
    # One line, one finding: a path this event removed is not also reported as merely missing.
    changed_at = {(f.file, f.line) for f in report.findings if f.code == "CITES_CHANGED_PATH"}
    report.findings = [f for f in report.findings
                       if not (f.code == "BROKEN_REF" and (f.file, f.line) in changed_at)]
    report.findings.sort(key=lambda f: (f.file, f.line, CODES.index(f.code)))
    return report


def _on_alarm(signum: int, frame: object) -> None:
    raise TimeoutError("knowledge refresh exceeded its wall-clock limit")


def main(argv: list[str] | None = None) -> int:
    """Entry point for ``python -m agentteams.knowledge_refresh`` (the hooks' command).

    Args:
        argv: Arguments (defaults to ``sys.argv[1:]``).

    Returns:
        0, or 3 for a strict-mode refusal. Any internal error prints one line and returns 0: a
        knowledge check never fails a commit, push, merge or stop by crashing.

    Raises:
        Nothing.
    """
    parser = argparse.ArgumentParser(prog="python -m agentteams.knowledge_refresh",
                                     description="Check agent knowledge at commit, push, merge or session close.")
    parser.add_argument("--event", choices=EVENTS, default="manual")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--remote", default="")
    parser.add_argument("--push-input", default="", help="file holding a pre-push hook's standard input")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--stop-hook", action="store_true", help="read a Claude Stop hook payload on stdin")
    args = parser.parse_args(argv)
    # Imported here, not at module level: knowledge_report imports this module. Under ``python -m`` this
    # loads agentteams.knowledge_refresh a second time under its real name, which is harmless.
    from agentteams.knowledge_report import render_json, render_text, stop_decision

    try:
        if hasattr(signal, "SIGALRM"):  # a hook must not hang a commit, a merge or a stop
            signal.signal(signal.SIGALRM, _on_alarm)
            signal.alarm(HOOK_WALL_SECONDS)
        root = Path(args.repo).resolve()
        if args.stop_hook:
            try:
                payload = json.loads(sys.stdin.read() or "{}")
            except ValueError:
                payload = {}
            active = bool(payload.get("stop_hook_active")) if isinstance(payload, dict) else False
            out = stop_decision(refresh(root, "session-end", apply=True), root, stop_hook_active=active)
            if out:
                print(out)
            return 0
        push_input = ""
        if args.push_input:
            try:
                with open(args.push_input, encoding="utf-8", errors="replace") as fh:
                    push_input = fh.read(1 << 16)
            except OSError:
                push_input = ""
        report = refresh(root, args.event, apply=args.apply, push_input=push_input, remote=args.remote)
        text = render_json(report) if args.json else render_text(report)
        if text:
            print(text, file=sys.stdout if args.json else sys.stderr)
        return report.exit_code()
    except (OSError, ValueError, RuntimeError, ImportError, KeyError, TypeError, AttributeError,
            IndexError, re.error) as exc:
        # The one process boundary: advisory by contract, so a crash or a timeout (TimeoutError is
        # an OSError) never fails a commit, push, merge or stop.
        print(f"agentteams: knowledge refresh skipped ({type(exc).__name__})", file=sys.stderr)
        return 0
    finally:
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
