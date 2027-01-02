"""Surface (C): CI parity guard ensuring template docs match ``AGENTTEAMS_REMEDIATION_HEADERS``."""

from __future__ import annotations

import re
from pathlib import Path

from agentteams.liaison_logs import AGENTTEAMS_REMEDIATION_HEADERS

TEMPLATES_ROOT = Path(__file__).resolve().parents[1] / "agentteams" / "templates"


def test_retrospective_remediation_template_csv_schema_matches_headers() -> None:
    path = TEMPLATES_ROOT / "universal" / "retrospective-remediation.reference.template.md"
    text = path.read_text(encoding="utf-8")
    section_match = re.search(r"## CSV Schema\n(.*?)(?:\n## |\Z)", text, re.DOTALL)
    assert section_match is not None, "Missing '## CSV Schema' section in retrospective-remediation.reference.template.md"
    cols = re.findall(r"^\|\s*`([a-z0-9_]+)`\s*\|", section_match.group(1), re.MULTILINE)
    assert cols == list(AGENTTEAMS_REMEDIATION_HEADERS), (
        f"retrospective-remediation.reference.template.md CSV schema {cols} drifted from "
        f"AGENTTEAMS_REMEDIATION_HEADERS {AGENTTEAMS_REMEDIATION_HEADERS}"
    )


def test_repo_liaison_template_csv_header_matches_headers() -> None:
    path = TEMPLATES_ROOT / "universal" / "repo-liaison.template.md"
    text = path.read_text(encoding="utf-8")
    m = re.search(r"`(date,source_repo,[^`]+)`", text)
    assert m is not None, "Missing inline CSV header in repo-liaison.template.md"
    cols = m.group(1).split(",")
    assert cols == list(AGENTTEAMS_REMEDIATION_HEADERS), (
        f"repo-liaison.template.md CSV header {cols} drifted from "
        f"AGENTTEAMS_REMEDIATION_HEADERS {AGENTTEAMS_REMEDIATION_HEADERS}"
    )


def test_all_templates_documenting_remediation_csv_columns_match_canonical() -> None:
    """Any template under ``templates/`` listing ``date,source_repo,...`` or a CSV Schema table must stay in sync."""
    expected = list(AGENTTEAMS_REMEDIATION_HEADERS)
    for template in sorted(TEMPLATES_ROOT.rglob("*.template.md")):
        text = template.read_text(encoding="utf-8")
        for inline in re.findall(r"`(date,source_repo,[^`]+)`", text):
            assert inline.split(",") == expected, f"{template.relative_to(TEMPLATES_ROOT)}: {inline}"
        if "agentteams-remediation-log.csv" in text and "## CSV Schema" in text:
            sec = re.search(r"## CSV Schema\n(.*?)(?:\n## |\Z)", text, re.DOTALL)
            assert sec is not None
            cols = re.findall(r"^\|\s*`([a-z0-9_]+)`\s*\|", sec.group(1), re.MULTILINE)
            assert cols == expected, f"{template.relative_to(TEMPLATES_ROOT)}: {cols}"
