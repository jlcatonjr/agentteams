"""budget.py — Agent-file efficiency lint (token-budget + cache-prefix shape).

Read-only audit over the live `.agent.md` files. Two checks:

1. **Token budget.** Estimates per-file token count (chars/4 heuristic; coarse
   but stable across files). Warns when a file exceeds `BUDGET_WARN_LINES`
   and fails when it exceeds `BUDGET_FAIL_LINES`. Orchestrator-class agents
   get a higher budget (`ORCHESTRATOR_FAIL_LINES`) because they enumerate
   the team. Tunable constants — change deliberately.

2. **Prefix-cache friendliness.** Anthropic prompt caching keys on the
   stable prefix of the prompt. Volatile content (timestamps, hashes,
   per-run values) within the first `PREFIX_WINDOW_LINES` causes the
   cache to miss on every refresh. Flags ISO-date patterns outside HTML
   comments in the prefix window.

Both checks are advisory — they emit findings; remediation goes to
`@agent-refactor` per the constitutional gate.

Plan: 3.1 + 3.4 from the 2026-05-27 efficiency review.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

# --------------------------------------------------------------------------
# Tunable thresholds. Adjust deliberately; doc the rationale in CHANGELOG.
# --------------------------------------------------------------------------

#: Warn when a non-orchestrator agent file exceeds this many lines.
#: Derived from current p75 size (~165 lines) + headroom.
BUDGET_WARN_LINES = 300

#: Fail when a non-orchestrator agent file exceeds this many lines.
#: Picked to flag the current orchestrator (466 lines) as a one-off
#: exception requiring the orchestrator carve-out below.
BUDGET_FAIL_LINES = 600

#: Orchestrator-class fail threshold (the orchestrator enumerates the team).
ORCHESTRATOR_FAIL_LINES = 1000

#: Lines inspected for prefix-cache friendliness. The first 60 lines
#: typically contain front matter + identity + role description — the
#: portion that benefits most from caching.
PREFIX_WINDOW_LINES = 60

#: Coarse char-to-token ratio used for the budget estimate.
CHARS_PER_TOKEN = 4

_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


@dataclass
class BudgetFinding:
    """One advisory finding about an agent file."""
    file: str
    category: str  # "budget-warn" | "budget-fail" | "prefix-volatile"
    severity: str  # "warn" | "fail"
    message: str


@dataclass
class BudgetReport:
    """Aggregate of all budget findings."""
    scanned_files: int = 0
    findings: list[BudgetFinding] = field(default_factory=list)

    @property
    def has_failures(self) -> bool:
        return any(f.severity == "fail" for f in self.findings)


def _is_orchestrator(rel_path: str) -> bool:
    return rel_path.endswith("orchestrator.agent.md")


def _strip_html_comments(text: str) -> str:
    return _HTML_COMMENT_RE.sub("", text)


def _check_budget(rel_path: str, lines: list[str], chars: int, findings: list[BudgetFinding]) -> None:
    """3.1 — file-size budget."""
    n = len(lines)
    fail_thresh = ORCHESTRATOR_FAIL_LINES if _is_orchestrator(rel_path) else BUDGET_FAIL_LINES
    approx_tokens = chars // CHARS_PER_TOKEN
    if n > fail_thresh:
        findings.append(BudgetFinding(
            file=rel_path,
            category="budget-fail",
            severity="fail",
            message=f"{n} lines (~{approx_tokens} tokens) exceeds fail threshold {fail_thresh}",
        ))
    elif n > BUDGET_WARN_LINES and not _is_orchestrator(rel_path):
        findings.append(BudgetFinding(
            file=rel_path,
            category="budget-warn",
            severity="warn",
            message=f"{n} lines (~{approx_tokens} tokens) exceeds warn threshold {BUDGET_WARN_LINES}",
        ))


def _check_prefix_cache(rel_path: str, lines: list[str], findings: list[BudgetFinding]) -> None:
    """3.4 — prefix-cache friendliness: no volatile dates in first PREFIX_WINDOW_LINES."""
    prefix = "\n".join(lines[:PREFIX_WINDOW_LINES])
    cleaned = _strip_html_comments(prefix)
    matches = _ISO_DATE_RE.findall(cleaned)
    if matches:
        sample = matches[:3]
        more = f" (+{len(matches) - 3} more)" if len(matches) > 3 else ""
        findings.append(BudgetFinding(
            file=rel_path,
            category="prefix-volatile",
            severity="warn",
            message=(
                f"ISO-date(s) within first {PREFIX_WINDOW_LINES} lines outside HTML comments: "
                f"{', '.join(sample)}{more}. Move to a fenced section lower in the file "
                f"or wrap in an HTML comment to preserve prompt-cache hits."
            ),
        ))


def scan_directory(agents_dir: Path) -> BudgetReport:
    """Audit every `*.agent.md` file directly under `agents_dir` (not recursive).

    Skips `.agentteams-backups/` by virtue of being non-recursive.
    """
    report = BudgetReport()
    if not agents_dir.is_dir():
        return report

    for agent_file in sorted(agents_dir.glob("*.agent.md")):
        try:
            content = agent_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        lines = content.splitlines()
        rel = agent_file.name
        report.scanned_files += 1
        _check_budget(rel, lines, len(content), report.findings)
        _check_prefix_cache(rel, lines, report.findings)
    return report


def _unreadable(rel: str, exc: OSError) -> BudgetFinding:
    """A file that could not be read is reported, never counted as 0 bytes (CH-23)."""
    return BudgetFinding(file=rel, severity="warn", category="instruction-budget",
                         message=f"could not read the file to measure it ({type(exc).__name__})")


def _governance_findings(data: bytes) -> list[BudgetFinding]:
    """A WARN naming each governance section of the ``AGENTS.md`` in *data* that Antigravity does not read whole.

    The position check in ``emit.py`` sees only a fresh render; an update keeps an older file's section order.
    """
    from agentteams.agents_md_order import REORDER_FLAG, governance_overruns
    from agentteams.rules_projection import ANTIGRAVITY_BUDGET_BYTES

    command = f"`agentteams {REORDER_FLAG} --project . --dry-run`"
    try:
        over = governance_overruns(data.decode("utf-8"))
    except ValueError as exc:  # UnicodeDecodeError included
        message = (f"could not check that the governance sections end within the first {ANTIGRAVITY_BUDGET_BYTES} B "
                   f"({exc})")
    else:
        if not over:
            return []
        listed = ", ".join(f"{sid} ends at byte {end}" for sid, end in over)
        message = (f"governance past the {ANTIGRAVITY_BUDGET_BYTES} B Antigravity reads, so it is lost to it: {listed}. "
                   f"Preview the fix with {command}; without --dry-run it moves these sections to the top")
    return [BudgetFinding(file="AGENTS.md", severity="warn", category="governance-position", message=message)]


def scan_instruction_budgets(project_root: Path) -> BudgetReport:
    """Check shared ``AGENTS.md`` and ``.agents/rules/*.md`` against multi-surface byte caps (R2).

    - ``AGENTS.md``: warns above ``ANTIGRAVITY_BUDGET_BYTES`` (24,000 B), fails above ``CODEX_BUDGET_BYTES`` (32,768 B),
      and warns for each governance section that ends past ``ANTIGRAVITY_BUDGET_BYTES`` in the file on disk.
    - ``.agents/rules/*.md``: warns above ``ANTIGRAVITY_BUDGET_BYTES`` (24,000 B).
    """
    from agentteams.rules_projection import ANTIGRAVITY_BUDGET_BYTES, CODEX_BUDGET_BYTES

    report = BudgetReport()
    agents_md = project_root / "AGENTS.md"
    if agents_md.is_file() and not agents_md.is_symlink():
        report.scanned_files += 1
        try:
            data = agents_md.read_bytes()
            nbytes: int | None = len(data)
        except OSError as exc:
            data, nbytes = b"", None
            report.findings.append(_unreadable("AGENTS.md", exc))
        if nbytes is None:
            pass
        elif nbytes > CODEX_BUDGET_BYTES:
            report.findings.append(BudgetFinding(
                file="AGENTS.md",
                severity="fail",
                category="instruction-budget",
                message=(
                    f"{nbytes} bytes exceeds Codex ({CODEX_BUDGET_BYTES} B) and "
                    f"Antigravity ({ANTIGRAVITY_BUDGET_BYTES} B) caps"
                ),
            ))
        elif nbytes > ANTIGRAVITY_BUDGET_BYTES:
            report.findings.append(BudgetFinding(
                file="AGENTS.md",
                severity="warn",
                category="instruction-budget",
                message=f"{nbytes} bytes exceeds Antigravity cap ({ANTIGRAVITY_BUDGET_BYTES} B)",
            ))
        if nbytes is not None and nbytes > ANTIGRAVITY_BUDGET_BYTES:
            report.findings.extend(_governance_findings(data))

    rules_dir = project_root / ".agents" / "rules"
    if rules_dir.is_dir() and not rules_dir.is_symlink():
        for rule_file in sorted(rules_dir.glob("*.md")):
            if rule_file.is_symlink() or not rule_file.is_file():
                continue
            report.scanned_files += 1
            try:
                nbytes = len(rule_file.read_bytes())
            except OSError as exc:
                report.findings.append(_unreadable(f".agents/rules/{rule_file.name}", exc))
                continue
            if nbytes > ANTIGRAVITY_BUDGET_BYTES:
                report.findings.append(BudgetFinding(
                    file=f".agents/rules/{rule_file.name}",
                    severity="warn",
                    category="instruction-budget",
                    message=f"{nbytes} bytes exceeds Antigravity rule cap ({ANTIGRAVITY_BUDGET_BYTES} B)",
                ))
    return report


_SECTION_RE = re.compile(r"^## +(.+?)[ \t]*$", re.MULTILINE)


def agents_md_budget_warning(text: str, label: str = "AGENTS.md") -> str | None:
    """One warning line when a rendered root ``AGENTS.md`` is over ``ANTIGRAVITY_BUDGET_BYTES`` (D6b-1).

    Advisory only: the total size never fails generation (an authorization fence that ends past the
    budget does; see ``authorization_fence_errors``). The largest contributors are the three biggest
    ``## `` sections by bytes (the text before the first heading counts as ``(header)``). Authorization
    fences past the budget, which only an already deployed file may keep, are named with the remedy.

    Args:
        text: The AGENTS.md text as written (or, in a dry run, as it would be written).
        label: The path to name in the warning.

    Returns:
        The warning, or None when the file is within the budget.
    """
    from agentteams.rules_projection import ANTIGRAVITY_BUDGET_BYTES

    if not isinstance(text, str):
        raise TypeError(f"text must be str, not {type(text).__name__}")
    nbytes = len(text.encode("utf-8"))
    if nbytes <= ANTIGRAVITY_BUDGET_BYTES:
        return None
    marks = [(m.start(), m.group(1)) for m in _SECTION_RE.finditer(text)]
    spans = [(0, "(header)"), *marks]
    sizes = []
    for i, (start, name) in enumerate(spans):
        end = spans[i + 1][0] if i + 1 < len(spans) else len(text)
        sizes.append((len(text[start:end].encode("utf-8")), name))
    def _clean(name: str) -> str:
        name = "".join(ch for ch in name if ch.isprintable())
        return name if len(name) <= 60 else name[:57] + "..."

    top = ", ".join(f"{_clean(name)} {size} B" for size, name in sorted(sizes, reverse=True)[:3])
    cut = ", ".join(sid for sid, end, _ in _authorization_fence_ends(text) if end > ANTIGRAVITY_BUDGET_BYTES)
    return (f"{label}: {nbytes} bytes exceeds the {ANTIGRAVITY_BUDGET_BYTES}-byte instruction budget "
            f"(Antigravity cap; generation continues). Largest sections: {top}."
            + (f" Antigravity does not read all of: {cut}. To fix it, move the governance sections up together, "
               "constitutional_core first, markers included, to just below the generated notice." if cut else ""))


#: The authorization fences Antigravity must read whole: each must END within its first
#: ``ANTIGRAVITY_BUDGET_BYTES`` bytes of ``AGENTS.md`` (the template puts governance first for this).
# Must stay a subset of fences._TEMPLATE_AUTHORITATIVE_FENCES (tests/test_agents_md_size_ratchet.py).
AUTHORIZATION_FENCE_IDS = ("toolchain_group_rule", "github_management_rule", "dev_merge_rule", "managed_merge_rule",
                           "session_work_rule")
_FENCE_END_RE = re.compile(r"<!--\s*AGENTTEAMS:END\s+([A-Za-z0-9_]+)\s*-->")


def _authorization_fence_ends(text: str) -> list[tuple[str, int, bool]]:
    """``(fence_id, end_byte, has_begin)`` for each authorization fence END marker, in document order."""
    out = []
    for m in _FENCE_END_RE.finditer(text):
        if m.group(1) in AUTHORIZATION_FENCE_IDS:
            begin = re.search(rf"<!--\s*AGENTTEAMS:BEGIN\s+{m.group(1)}\s+v=\d+\s*-->", text[: m.start()])
            out.append((m.group(1), len(text[: m.end()].encode("utf-8")), begin is not None))
    return out


def authorization_fence_overruns(text: str) -> list[tuple[str, int]]:
    """``(fence_id, end_byte)`` for each authorization fence that ends past ``ANTIGRAVITY_BUDGET_BYTES``,
    or whose END marker has no BEGIN marker before it.

    Args:
        text: A root ``AGENTS.md`` as rendered.

    Returns:
        The overrunning fences, in document order; empty when every one fits (or none is present).
    """
    from agentteams.rules_projection import ANTIGRAVITY_BUDGET_BYTES

    return [(sid, end) for sid, end, begun in _authorization_fence_ends(text)
            if end > ANTIGRAVITY_BUDGET_BYTES or not begun]


def _deployed_overrun_ends(target: Path, rendered: str) -> dict[str, int]:
    """``{fence_id: end_byte}`` for the authorization fences already past the limit in the file at *target*.

    Empty (so the render gets no allowance) for a missing, symlinked or unreadable file, and unless every fence
    in that file and in *rendered* is well formed and used once: a merge drops the text before a stray END.
    """
    from agentteams.rules_projection import ANTIGRAVITY_BUDGET_BYTES
    from agentteams.unfenced import validate_fences

    if target.is_symlink() or not target.is_file():
        return {}
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    if isinstance(validate_fences(text), str) or isinstance(validate_fences(rendered), str):
        return {}
    return {sid: end for sid, end, _ in _authorization_fence_ends(text) if end > ANTIGRAVITY_BUDGET_BYTES}


def _root_file(output_dir: Path, rel_path: str) -> Path:
    """The file a write to *rel_path* reaches, its last component unresolved so a symlink there still shows."""
    return Path(os.path.normpath(output_dir.resolve() / rel_path))


def authorization_fence_errors(rendered_files: list[tuple[str, str]], output_dir: Path | None = None) -> list[str]:
    """Hard errors for each rendered root ``AGENTS.md`` whose authorization fences pass the Antigravity limit.

    Unlike :func:`agents_md_budget_warning` (total size, advisory), this fails generation: Antigravity reads
    only the first ``ANTIGRAVITY_BUDGET_BYTES`` bytes and would silently lose part of an authorization rule.
    The fresh render is checked, before any write; a merge keeps a deployed file's own section order.

    Codex and Grok render an ``AGENTS.md`` another framework owns as its current text plus their own block, so
    a file deployed before governance moved to the top would fail every one of their updates. A fence that
    already ends past the limit on disk and ends no later in the render is therefore not an error, provided
    every fence in both texts is well formed; :func:`agents_md_budget_warning` names it instead.

    Args:
        rendered_files: The ``(rel_path, content)`` pairs about to be emitted.
        output_dir: The agents output directory the paths are relative to; None compares with nothing on disk.

    Returns:
        One error line per offending file; empty when all fit.
    """
    from agentteams.rules_projection import ANTIGRAVITY_BUDGET_BYTES

    errors = []
    for rel_path, content in rendered_files:
        if Path(rel_path).name != "AGENTS.md":
            continue
        deployed = {} if output_dir is None else _deployed_overrun_ends(_root_file(output_dir, rel_path), content)
        bad = [(sid, end) for sid, end, begun in _authorization_fence_ends(content)
               if not begun or end > max(ANTIGRAVITY_BUDGET_BYTES, deployed.get(sid, 0))]
        if bad:
            listed = ", ".join(f"{sid} ends at byte {end}" for sid, end in bad)
            errors.append(f"{rel_path}: authorization fence past the {ANTIGRAVITY_BUDGET_BYTES}-byte Antigravity "
                          f"read limit or missing its BEGIN marker ({listed}); not written.")
    return errors


def warn_agents_md_budget(rendered_files: list[tuple[str, str]], output_dir: Path, *, dry_run: bool) -> list[str]:
    """Print :func:`agents_md_budget_warning` for each emitted ``AGENTS.md``, read back from disk after a write.

    Args:
        rendered_files: The ``(rel_path, content)`` pairs the emit run was given.
        output_dir: The agents output directory the paths are relative to.
        dry_run: When True, nothing was written, so the rendered content is measured.

    Returns:
        The warnings printed (to stderr).
    """
    import sys

    warnings: list[str] = []
    for rel_path, content in rendered_files:
        if Path(rel_path).name != "AGENTS.md":
            continue
        target = _root_file(output_dir, rel_path)
        text = content
        if not dry_run and target.is_file() and not target.is_symlink():
            try:
                text = target.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                warnings.append(f"{target}: size not checked ({exc}).")
                continue
        message = agents_md_budget_warning(text, str(target))
        if message:
            warnings.append(message)
    for message in warnings:
        print(f"  \u26a0  {message}", file=sys.stderr)
    return warnings


def print_report(report: BudgetReport) -> None:
    """Human-readable summary for CLI / daily-pipeline log."""
    print(f"Agent-budget scan: {report.scanned_files} file(s)")
    if not report.findings:
        print("  ✓ No findings.")
        return
    warns = sum(1 for f in report.findings if f.severity == "warn")
    fails = sum(1 for f in report.findings if f.severity == "fail")
    print(f"  {fails} fail, {warns} warn")
    for f in report.findings:
        marker = "✗" if f.severity == "fail" else "⚠"
        print(f"  {marker} {f.file} [{f.category}] {f.message}")
