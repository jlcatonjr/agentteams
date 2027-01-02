"""_doctor_sot.py — Cross-surface control-plane checks for ``--doctor`` (R2 Surface B).

Detects three control-plane invariants without invoking deliverable AST scanning:

1. **Dual project descriptor divergence:** ``brief.json`` vs. ``.github/agents/_build-description.json``.
2. **CSV governance log header drift:** ``agentteams-remediation-log.csv`` header vs.
   :data:`agentteams.liaison_logs.AGENTTEAMS_REMEDIATION_HEADERS`.
3. **Fenced-vs-unfenced instruction path contradictions:** canonical ``plans/YYYY-Www/`` rules
   contradicted by unfenced or separately managed write directives targeting legacy ``tmp/by-week/``
   plan storage (explicitly permitting legacy read-fallback wording).
"""

from __future__ import annotations

import csv
import io
import json
import logging
import re
from pathlib import Path
from typing import Any

from agentteams.atomicio import read_regular_nofollow
from agentteams.liaison_logs import AGENTTEAMS_REMEDIATION_CSV, AGENTTEAMS_REMEDIATION_HEADERS
from agentteams.plan_paths import LEGACY_PLAN_DIR, PLAN_DIR
from agentteams.prompt_roots import TEAM_AGENT_GLOBS

_LOG = logging.getLogger(__name__)

_MAX_BYTES = 2 * 1024 * 1024

_GOVERNED_DESCRIPTOR_KEYS: tuple[str, ...] = (
    "selected_archetypes",
    "governance_agents",
    "retrieval_integration",
    "write_policy",
    "privilege_profile",
    "deliverables",
    "team_id",
    "framework",
    "frameworks",
    "project_name",
    "output_format",
    "deliverable_type",
    "domain",
    "primary_output_dir",
    "project_rules_source",
    "frozen_surfaces",
    "agent_runtime",
    "control_plane_protect",
    "coordination_protocol",
)
_IGNORED_DESCRIPTOR_META: frozenset[str] = frozenset({
    "generated_at", "built_at", "description_path", "agentteams_version", "build_timestamp",
})

_FENCE_BEGIN_RE = re.compile(r"<!--\s*AGENTTEAMS:BEGIN\s+([A-Za-z0-9_]+)\b[^>]*-->")
_FENCE_END_RE = re.compile(r"<!--\s*AGENTTEAMS:END\s+([A-Za-z0-9_]+)\s*-->")
_CANONICAL_PLAN_RE = re.compile(r"(?:^|[^A-Za-z0-9_])plans/(?:YYYY-Www|\\d\{4\}-W|)?")
_READ_FALLBACK_RE = re.compile(
    r"\b(?:read(?:\s+only|\s+earlier|\s+legacy)?|earlier\s+plans?|older\s+plans?|"
    r"legacy\s+undated|before\s+the\s+move|migrated|moved\s+out\s+of|still\s+read|"
    r"historical|archived|never\s+write|do\s+not\s+write|instead\s+of)\b",
    re.IGNORECASE,
)
_WRITE_DIRECTIVE_RE = re.compile(
    r"(?:\b(?:save|saved|write|written|record|recorded|create|created|store|stored|"
    r"output|place|put|commit|direct|mandate|target)\b|->|\b(?:to|in|into|under)\s+`?"
    + re.escape(LEGACY_PLAN_DIR)
    + r")",
    re.IGNORECASE,
)


def _read_text_contained(root: Path, path: Path) -> str | None:
    if path.is_symlink() or not path.is_file():
        return None
    try:
        if not path.resolve().is_relative_to(root.resolve()):
            return None
        return read_regular_nofollow(path, _MAX_BYTES).decode("utf-8")
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def _read_json_contained(root: Path, path: Path) -> tuple[dict[str, Any] | None, str | None]:
    text = _read_text_contained(root, path)
    if text is None:
        return None, "unreadable or outside project root"
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, f"invalid JSON ({exc})"
    if not isinstance(data, dict):
        return None, "JSON root is not an object"
    return data, None


def check_dual_descriptors(root: Path) -> list[str]:
    """Check 1: Detect governed-key divergence between ``brief.json`` and ``_build-description.json``."""
    brief_path = root / "brief.json"
    stub_path = root / ".github" / "agents" / "_build-description.json"
    if not (brief_path.is_file() and stub_path.is_file()):
        return []
    if brief_path.is_symlink() or stub_path.is_symlink():
        return []

    brief_doc, brief_err = _read_json_contained(root, brief_path)
    stub_doc, stub_err = _read_json_contained(root, stub_path)
    if brief_err is not None:
        return [f"  !  WARN brief.json vs .github/agents/_build-description.json: brief.json {brief_err}"]
    if stub_err is not None:
        return [
            "  !  WARN brief.json vs .github/agents/_build-description.json: "
            f".github/agents/_build-description.json {stub_err}"
        ]
    assert brief_doc is not None and stub_doc is not None

    diverging: list[str] = []
    for key in _GOVERNED_DESCRIPTOR_KEYS:
        if (key in brief_doc or key in stub_doc) and brief_doc.get(key) != stub_doc.get(key):
            diverging.append(key)
    for key in sorted((set(brief_doc) & set(stub_doc)) - set(_GOVERNED_DESCRIPTOR_KEYS) - _IGNORED_DESCRIPTOR_META):
        if brief_doc[key] != stub_doc[key]:
            diverging.append(key)

    if not diverging:
        return []
    return [
        "  !  WARN dual project descriptors diverge (`brief.json` vs `.github/agents/_build-description.json`) "
        f"on key(s): {', '.join(diverging)}. Consolidate into one canonical brief before next `--update`."
    ]


def _remediation_log_candidates(root: Path) -> list[Path]:
    candidates: list[Path] = [root / "references" / AGENTTEAMS_REMEDIATION_CSV]
    for team_rel in sorted(TEAM_AGENT_GLOBS):
        candidates.append(root / team_rel / "references" / AGENTTEAMS_REMEDIATION_CSV)
    candidates.append(root / ".agents" / "references" / AGENTTEAMS_REMEDIATION_CSV)
    candidates.append(root / ".agents" / "agents" / "references" / AGENTTEAMS_REMEDIATION_CSV)

    seen: set[Path] = set()
    unique: list[Path] = []
    root_resolved = root.resolve()
    for cand in candidates:
        if cand.is_symlink() or not cand.is_file():
            continue
        try:
            resolved = cand.resolve()
        except OSError as exc:
            _LOG.debug("skipping unresolvable %s: %s", cand, exc)
            continue
        if not resolved.is_relative_to(root_resolved) or resolved in seen:
            continue
        seen.add(resolved)
        unique.append(cand)
    return unique


def check_remediation_log_headers(root: Path) -> list[str]:
    """Check 2: Detect ``agentteams-remediation-log.csv`` header drift vs. ``AGENTTEAMS_REMEDIATION_HEADERS``."""
    canonical = tuple(AGENTTEAMS_REMEDIATION_HEADERS)
    lines: list[str] = []
    for path in _remediation_log_candidates(root):
        text = _read_text_contained(root, path)
        rel = path.relative_to(root).as_posix()
        if text is None:
            lines.append(f"  !  WARN {rel}: could not read remediation log CSV")
            continue
        reader = csv.reader(io.StringIO(text.lstrip("\ufeff")))
        header = tuple(next(reader, []))
        if header != canonical:
            lines.append(
                f"  !  WARN {rel}: CSV header drift — observed {len(header)} column(s) {header}, "
                f"expected {len(canonical)} canonical columns {canonical} (agentteams/liaison_logs.py)."
            )
    return lines


def _instruction_surfaces(root: Path) -> list[Path]:
    rels: list[str] = [
        "AGENTS.md",
        "AGENTS.override.md",
        "CLAUDE.md",
        ".claude/CLAUDE.md",
        ".github/copilot-instructions.md",
        ".goosehints",
        ".agents/rules/agentteams-orchestrator-bridge.md",
        "references/orchestrator-workflows.reference.md",
        ".agents/references/orchestrator-workflows.reference.md",
        ".agents/agents/references/orchestrator-workflows.reference.md",
    ]
    for team_rel in sorted(TEAM_AGENT_GLOBS):
        rels.append(f"{team_rel}/references/orchestrator-workflows.reference.md")

    seen: set[Path] = set()
    surfaces: list[Path] = []
    root_resolved = root.resolve()
    for rel in rels:
        cand = root / rel
        if cand.is_symlink() or not cand.is_file():
            continue
        try:
            resolved = cand.resolve()
        except OSError as exc:
            _LOG.debug("skipping unresolvable %s: %s", cand, exc)
            continue
        if not resolved.is_relative_to(root_resolved) or resolved in seen:
            continue
        seen.add(resolved)
        surfaces.append(cand)
    return surfaces


def _workspace_has_canonical_plan_rule(surfaces: list[tuple[Path, str]]) -> bool:
    for _, text in surfaces:
        fence: str | None = None
        for line in text.splitlines():
            if m := _FENCE_BEGIN_RE.search(line):
                fence = m.group(1)
                continue
            if _FENCE_END_RE.search(line):
                fence = None
                continue
            if fence in ("session_work_rule", "constitutional_rules_baseline") and _CANONICAL_PLAN_RE.search(line):
                return True
            if "Rule 9" in line and f"{PLAN_DIR}/" in line:
                return True
    return False


def check_plan_path_contradictions(root: Path) -> list[str]:
    """Check 3: Flag unfenced or unmanaged plan write directives contradicting canonical ``plans/YYYY-Www/``."""
    raw_surfaces: list[tuple[Path, str]] = []
    for path in _instruction_surfaces(root):
        text = _read_text_contained(root, path)
        if text is not None:
            raw_surfaces.append((path, text))

    if not _workspace_has_canonical_plan_rule(raw_surfaces):
        return []

    findings: list[str] = []
    for path, text in raw_surfaces:
        rel = path.relative_to(root).as_posix()
        fence: str | None = None
        for lineno, line in enumerate(text.splitlines(), start=1):
            if m := _FENCE_BEGIN_RE.search(line):
                fence = m.group(1)
                continue
            if _FENCE_END_RE.search(line):
                fence = None
                continue
            if fence in ("session_work_rule", "constitutional_rules_baseline"):
                continue
            if LEGACY_PLAN_DIR not in line:
                continue
            if _READ_FALLBACK_RE.search(line):
                continue
            if not _WRITE_DIRECTIVE_RE.search(line):
                continue
            fence_status = "fenced" if fence is not None else "unfenced"
            findings.append(
                f"  !  WARN {rel}:{lineno} ({fence_status}): legacy plan write directive targets "
                f"`{LEGACY_PLAN_DIR}/YYYY-Www/` while canonical rule specifies `{PLAN_DIR}/YYYY-Www/`."
            )
    return findings


def sot_control_plane_lines(root: Path) -> tuple[list[str], int]:
    """Run all three R2 control-plane checks for ``--doctor``."""
    lines: list[str] = []
    lines.extend(check_dual_descriptors(root))
    lines.extend(check_remediation_log_headers(root))
    lines.extend(check_plan_path_contradictions(root))
    return lines, 0


__all__ = [
    "check_dual_descriptors",
    "check_plan_path_contradictions",
    "check_remediation_log_headers",
    "sot_control_plane_lines",
]
