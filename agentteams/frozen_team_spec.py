"""frozen_team_spec.py — Offline frozen team-spec compiler & digest verifier (Track M2 A3).

Stdlib-only; integrity-pinned in :data:`agentteams.integrity.ENFORCEMENT_MODULES`.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from agentteams import analyze, brief_schema
from agentteams.write_policy import ORCHESTRATOR_SLUGS

_HUB_SLUG = "orchestrator"


def _canonical_json_sha256(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def compile_frozen_team_spec(
    brief: dict[str, Any],
    *,
    framework: str = "wasm",
    audit_rounds: int = 2,
) -> dict[str, Any]:
    """Validate *brief*, build hub-and-spoke bus edges, and compute canonical ``spec_digest``."""
    if not isinstance(brief, dict):
        raise ValueError("brief must be a dict")
    if isinstance(audit_rounds, bool) or not isinstance(audit_rounds, int) or audit_rounds < 0:
        raise ValueError(f"audit_rounds must be non-negative int, got {audit_rounds!r}")
    errors = brief_schema.schema_errors(brief)
    if errors:
        raise ValueError("brief failed schema validation: " + "; ".join(errors[:3]))

    manifest = analyze.build_manifest(brief, framework=framework)
    roster = sorted(set(str(s) for s in (manifest.get("agent_slug_list") or []) if str(s).strip()))
    if _HUB_SLUG not in roster:
        roster = sorted([_HUB_SLUG, *roster])

    allowed_edges: list[tuple[str, str]] = []
    for slug in roster:
        if slug in ORCHESTRATOR_SLUGS or slug == _HUB_SLUG:
            continue
        allowed_edges.append((_HUB_SLUG, slug))
        allowed_edges.append((slug, _HUB_SLUG))

    core: dict[str, Any] = {
        "schema_version": 1,
        "project_name": manifest.get("project_name", ""),
        "framework": framework,
        "write_policy": manifest.get("write_policy") or "default",
        "write_privilege_policy": manifest.get("write_privilege_policy"),
        "audit_rounds": audit_rounds,
        "hub": _HUB_SLUG,
        "roster": roster,
        "allowed_edges": [list(edge) for edge in allowed_edges],
    }
    return {**core, "spec_digest": _canonical_json_sha256(core)}


def verify_frozen_team_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Verify hub-and-spoke invariants and canonical SHA-256 ``spec_digest``; fail closed on tampering."""
    if not isinstance(spec, dict):
        raise ValueError("spec must be a dict")
    required = {"schema_version", "framework", "write_policy", "audit_rounds", "hub", "roster", "allowed_edges", "spec_digest"}
    missing = sorted(required - set(spec))
    if missing:
        raise ValueError(f"frozen team spec missing required keys: {missing}")

    hub = spec.get("hub")
    roster = spec.get("roster")
    edges = spec.get("allowed_edges")
    if hub != _HUB_SLUG:
        raise ValueError(f"invalid hub slug {hub!r}; expected {_HUB_SLUG!r}")
    if not isinstance(roster, list) or not roster or hub not in roster:
        raise ValueError("frozen team spec roster must include hub 'orchestrator'")
    roster_set = set(roster)
    if not isinstance(edges, list):
        raise ValueError("allowed_edges must be a list")
    for edge in edges:
        if not isinstance(edge, (list, tuple)) or len(edge) != 2:
            raise ValueError(f"malformed edge in allowed_edges: {edge!r}")
        src, dst = edge[0], edge[1]
        if src not in roster_set or dst not in roster_set:
            raise ValueError(f"edge references unknown roster slug: {edge!r}")
        if src != hub and dst != hub:
            raise ValueError(f"lateral non-hub edge forbidden in hub-and-spoke topology: {edge!r}")

    core = {k: v for k, v in spec.items() if k != "spec_digest"}
    expected = _canonical_json_sha256(core)
    if spec.get("spec_digest") != expected:
        raise ValueError(f"spec_digest mismatch (expected {expected}, got {spec.get('spec_digest')!r})")
    return spec
