"""Pytest integration for the agentteams-coord Protocol v2 post-production validator."""

from __future__ import annotations

from agentteams import _coord_postprod_validate


def test_postprod_end_to_end_validation_passes() -> None:
    report = _coord_postprod_validate.run_all_checks(include_live=False)
    failed = [c for c in report["checks"] if not c.get("passed")]
    assert report["passed"] is True, f"Post-production validation failed: {failed}"
    assert report["total"] == 6
