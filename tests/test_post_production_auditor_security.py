"""Regression tests ensuring post-production-auditor enforces C-2 and C-5 without bypasses."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from agentteams import analyze, render

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = (
    REPO_ROOT
    / "agentteams"
    / "templates"
    / "domain"
    / "post-production-auditor.template.md"
)
GUIDE_PATH = REPO_ROOT / "docs_src" / "post-production-auditor-guide.md"
SNAPSHOT_PATH = (
    REPO_ROOT
    / "examples"
    / "data-pipeline"
    / "expected"
    / "post-production-auditor.agent.md"
)
DATA_PIPELINE_BRIEF = json.loads(
    (REPO_ROOT / "examples" / "data-pipeline" / "brief.json").read_text(
        encoding="utf-8"
    )
)

_FORBIDDEN_BYPASS_RE = re.compile(
    r"two-person|dual[\s-]approval|dual-person|break-glass|"
    r"`EXCEPTION`\s+status|retrospective security audit",
    re.IGNORECASE,
)


@pytest.mark.parametrize(
    "path",
    [TEMPLATE_PATH, GUIDE_PATH, SNAPSHOT_PATH],
    ids=["template", "guide", "data-pipeline-snapshot"],
)
def test_no_two_person_or_break_glass_bypasses(path: Path) -> None:
    """Template, guide, and golden snapshot must not carry C-2/C-5 bypass paths."""
    text = path.read_text(encoding="utf-8")
    matches = _FORBIDDEN_BYPASS_RE.findall(text)
    assert not matches, f"{path.name} still contains bypass language: {matches}"


def test_template_requires_security_clearance_and_waits_when_unavailable() -> None:
    """Destructive remediation requires recorded @security clearance and waits otherwise."""
    text = TEMPLATE_PATH.read_text(encoding="utf-8")
    assert "recorded `@security` clearance before execution" in text
    assert "if `@security` is unavailable or unresponsive, destructive remediation waits" in text
    assert "Constitutional Core C-5" in text
    assert "Constitutional Core C-2" in text


def test_rendered_post_production_auditor_carries_no_bypasses() -> None:
    """Rendered post-production-auditor output enforces @security clearance without bypasses."""
    brief = copy.deepcopy(DATA_PIPELINE_BRIEF)
    manifest = analyze.build_manifest(brief)
    rendered = render.render_all(manifest, templates_dir=REPO_ROOT / "agentteams" / "templates")
    auditor_files = [
        content
        for filename, content in rendered
        if "post-production-auditor" in filename
    ]
    assert auditor_files, "post-production-auditor was not rendered for data-pipeline brief"
    for content in auditor_files:
        assert not _FORBIDDEN_BYPASS_RE.findall(content)
        assert "recorded `@security` clearance before execution" in content
