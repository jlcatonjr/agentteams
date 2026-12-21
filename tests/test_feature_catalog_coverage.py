"""CI coverage gate for agentteams/feature_catalog.py (WS3)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agentteams import feature_catalog
from agentteams.cli import app

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "agentteams" / "schemas" / "project-description.schema.json"

#: Top-level objects whose individual boolean/enum sub-toggles must also be explicitly cataloged.
_EXPANDED_SUBTOGGLE_OBJECTS: tuple[str, ...] = (
    "coord_receiver",
    "coordination_protocol",
    "wasm_sandbox",
    "wasm_runtime",
    "git_workflow",
    "vulnerability_scanning",
    "agent_refactor",
    "retrieval_integration",
)


def _walk_boolean_and_enum_paths(node: dict[str, Any], prefix: str) -> set[str]:
    paths: set[str] = set()
    props = node.get("properties")
    if not isinstance(props, dict):
        return paths
    for key, sub in props.items():
        if not isinstance(sub, dict):
            continue
        full = f"{prefix}.{key}" if prefix else key
        stype = sub.get("type")
        is_bool = stype == "boolean" or (isinstance(stype, list) and "boolean" in stype)
        is_enum = "enum" in sub
        if is_bool or is_enum:
            paths.add(full)
        if isinstance(sub.get("properties"), dict):
            paths.update(_walk_boolean_and_enum_paths(sub, full))
    return paths


def test_feature_catalog_100_percent_schema_coverage() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    by_key = feature_catalog.entries_by_key()
    assert len(by_key) == len(feature_catalog.FEATURE_CATALOG), "Duplicate keys in FEATURE_CATALOG"

    # 1. Every top-level schema property is covered.
    top_props = set(schema["properties"].keys())
    missing_top = sorted(top_props - set(by_key))
    assert not missing_top, f"Top-level schema properties missing from feature_catalog.py: {missing_top}"

    # 2. Every boolean/enum sub-toggle under key config objects is covered.
    nested_toggles: set[str] = set()
    for obj_key in _EXPANDED_SUBTOGGLE_OBJECTS:
        nested_toggles.update(_walk_boolean_and_enum_paths(schema["properties"][obj_key], obj_key))
    missing_nested = sorted(nested_toggles - set(by_key))
    assert not missing_nested, f"Nested boolean/enum schema properties missing from feature_catalog.py: {missing_nested}"

    # 3. Every catalog entry has non-empty summary, valid group, valid impact, and explicit recommended value.
    for entry in feature_catalog.FEATURE_CATALOG:
        assert entry.summary.strip(), f"{entry.key} missing summary"
        assert entry.title.strip(), f"{entry.key} missing title"
        assert entry.group in feature_catalog.VALID_GROUP_IDS, f"{entry.key} invalid group {entry.group!r}"
        assert entry.impact in feature_catalog.VALID_IMPACTS, f"{entry.key} invalid impact {entry.impact!r}"
        assert entry.recommended is not None, f"{entry.key} missing recommended value"
        if isinstance(entry.recommended, str):
            assert entry.recommended.strip(), f"{entry.key} has empty string recommended value"


def test_feature_catalog_operator_only_markers_and_cli_json(capsys: Any) -> None:
    by_key = feature_catalog.entries_by_key()
    assert by_key["authorized_managers"].operator_only is True
    assert by_key["authorized_managers"].impact == "trust-root"
    assert by_key["s10_cooldown_deprecated"].operator_only is True
    assert by_key["s10_cooldown_deprecated"].impact == "trust-root"
    assert by_key["enforce_decision_signing"].operator_only is True

    rc = app.main(["--list-features", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["groups"]) == 6
    assert payload["count"] == len(feature_catalog.FEATURE_CATALOG)
    assert "authorized_managers" in payload["operator_only_keys"]
    assert "s10_cooldown_deprecated" in payload["operator_only_keys"]

    rc_text = app.main(["--list-features"])
    assert rc_text == 0
    out_text = capsys.readouterr().out
    assert "AgentTeams Feature Catalog" in out_text
    assert "[OPERATOR-ONLY]" in out_text
