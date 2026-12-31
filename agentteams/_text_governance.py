"""_text_governance.py — voice-governance, deviation-catalog, taxonomy-extension, and roster helpers (#392).

Supports #392 Waves 1 and 2 while keeping output byte-identical for projects that do not opt in:

- Item 17: declared existing-agent workstream experts (deduplicated against ``components``).
- Item 2: ``voice_governance`` normalization and Markdown heading ingest.
- Items 3, 4, 5: ``style-guardian`` calibration-sources table, ``style_rules`` section, and
  numbered E/A/V deviation catalog (with ``E > A > V`` tie-break and project-catalog replacement).
- Item 10: ``quality-auditor`` optional ``defect_taxonomy`` extension reference table.
- Item 11b: Markdown ``## Source Repositories`` table ingest into ``source_repositories``.
"""

from __future__ import annotations

import re
from typing import Any

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_SEPARATOR_CELL_RE = re.compile(r"^:?-{2,}:?$")

#: Default A-series deviation catalog seeded from style-guardian.template.md (Item 4).
DEFAULT_A_SERIES_CATALOG: tuple[dict[str, str], ...] = (
    {
        "code": "A-01",
        "series": "A",
        "pattern": 'Filler openings ("It is important to note that...", "In conclusion...", "This highlights...")',
        "severity": "MEDIUM",
        "anchor": "paragraph/sentence opener",
    },
    {
        "code": "A-02",
        "series": "A",
        "pattern": 'Hedging without cause ("may perhaps", "could potentially", "it is worth considering")',
        "severity": "MEDIUM",
        "anchor": "clause modifier",
    },
    {
        "code": "A-03",
        "series": "A",
        "pattern": "Formulaic structures (three-part lists structured identically, repetitive clause patterns)",
        "severity": "MEDIUM",
        "anchor": "list or parallel clauses",
    },
    {
        "code": "A-04",
        "series": "A",
        "pattern": 'Vague intensifiers ("really", "very", "quite") without precision',
        "severity": "LOW",
        "anchor": "adjective/adverb",
    },
    {
        "code": "A-05",
        "series": "A",
        "pattern": "Over-qualification (unnecessary subjunctive stacking)",
        "severity": "LOW",
        "anchor": "verb phrase",
    },
)


def _inert_cell(text: str, limit: int = 240) -> str:
    """Flatten arbitrary brief text to a single table-safe line with no fence/HTML injection."""
    cleaned = re.sub(r"[<>]", "", str(text or "")).replace("|", "/")
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > limit:
        cleaned = cleaned[: limit - 1].rstrip() + "…"
    return cleaned


def normalize_declared_workstream_experts(
    raw: Any,
    component_slugs: set[str],
) -> list[dict[str, str]]:
    """Normalize optional ``workstream_experts`` declarations without duplicating ``components``.

    Accepts a list of slug strings or ``{"slug": ..., "name"|"description": ...}`` dicts.
    Any slug already emitted by ``components`` (either ``<slug>`` or ``<slug>-expert``) is skipped
    so re-ingesting or declaring existing agents never produces duplicate roster entries.
    """
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for item in raw:
        if isinstance(item, str):
            slug = item.strip().lstrip("@")
            label = "Existing project workstream expert"
        elif isinstance(item, dict):
            slug = str(item.get("slug", "")).strip().lstrip("@")
            label = str(item.get("name") or item.get("description") or "Existing project workstream expert").strip()
        else:
            continue
        if not slug or not _SLUG_RE.fullmatch(slug):
            continue
        if slug in seen or slug in component_slugs or slug.removesuffix("-expert") in component_slugs:
            continue
        seen.add(slug)
        out.append({"slug": slug, "name": _inert_cell(label, 160)})
    return out


def format_workstream_expert_list(
    components: list[dict[str, Any]],
    declared_experts: list[dict[str, str]] | None = None,
) -> str:
    """Format generated component experts plus declared existing-agent workstream experts (#392 Item 17)."""
    lines = [f"- `@{comp['slug']}-expert` — {comp['name']}" for comp in components]
    for exp in declared_experts or []:
        lines.append(f"- `@{exp['slug']}` — {exp['name']} *(existing agent)*")
    return "\n".join(lines) if lines else "No workstream experts defined."


def normalize_voice_governance(raw: Any) -> dict[str, Any]:
    """Return a clean normalized ``voice_governance`` dict, or ``{}`` when absent/empty."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    profile_ref = raw.get("profile_ref")
    if isinstance(profile_ref, str) and profile_ref.strip():
        out["profile_ref"] = profile_ref.strip()
    dev_ref = raw.get("deviation_catalog_ref")
    if isinstance(dev_ref, str) and dev_ref.strip():
        out["deviation_catalog_ref"] = dev_ref.strip()
    priority = raw.get("priority_order")
    if isinstance(priority, list):
        cleaned_p = [str(p).strip() for p in priority if str(p).strip()]
        if cleaned_p:
            out["priority_order"] = cleaned_p
    cal = raw.get("calibration_sources")
    if isinstance(cal, list):
        sources: list[dict[str, str]] = []
        for entry in cal:
            if not isinstance(entry, dict):
                continue
            path = str(entry.get("path", "")).strip()
            if not path:
                continue
            feats = entry.get("features", "")
            if isinstance(feats, list):
                feat_str = ", ".join(str(f).strip() for f in feats if str(f).strip())
            else:
                feat_str = str(feats or "").strip()
            sources.append({"path": path, "features": feat_str})
        if sources:
            out["calibration_sources"] = sources
    catalog = raw.get("deviation_catalog")
    if isinstance(catalog, list):
        rows: list[dict[str, str]] = []
        for entry in catalog:
            if not isinstance(entry, dict):
                continue
            code = str(entry.get("code", "")).strip()
            pattern = str(entry.get("pattern", "")).strip()
            if not code or not pattern:
                continue
            series = str(entry.get("series") or (code[0] if code[0] in ("E", "A", "V") else "A")).strip().upper()
            severity = str(entry.get("severity", "MEDIUM")).strip().upper()
            anchor = str(entry.get("anchor", "")).strip()
            rows.append({
                "code": code,
                "series": series,
                "pattern": pattern,
                "severity": severity,
                "anchor": anchor,
            })
        if rows:
            out["deviation_catalog"] = rows
    checks = raw.get("mechanical_checks")
    if isinstance(checks, list):
        cleaned_c = [c for c in checks if isinstance(c, (str, dict)) and c]
        if cleaned_c:
            out["mechanical_checks"] = cleaned_c
    return out


def format_style_guardian_calibration_section(vg: dict[str, Any]) -> str:
    """Render conditional calibration-sources and deviation-catalog fences for ``style-guardian`` (#392 Item 3).

    Returns ``""`` when ``voice_governance`` has neither ``calibration_sources`` nor
    ``deviation_catalog_ref`` nor ``profile_ref`` nor ``mechanical_checks``.
    """
    if not vg:
        return ""
    blocks: list[str] = []
    sources = vg.get("calibration_sources") or []
    if sources:
        lines = [
            "<!-- AGENTTEAMS:BEGIN calibration_sources v=1 -->",
            "## Calibration Sources",
            "",
            "| Path | Calibrated Features |",
            "|---|---|",
        ]
        for src in sources:
            lines.append(f"| `{_inert_cell(src['path'], 200)}` | {_inert_cell(src.get('features') or '—', 240)} |")
        lines.append("<!-- AGENTTEAMS:END calibration_sources -->")
        blocks.append("\n".join(lines))
    dev_ref = vg.get("deviation_catalog_ref")
    checks = vg.get("mechanical_checks") or []
    if dev_ref or checks:
        lines = ["<!-- AGENTTEAMS:BEGIN deviation_catalog_ref v=1 -->"]
        if dev_ref:
            lines.append(f"**Project deviation catalog:** `{_inert_cell(dev_ref, 200)}`")
        if checks:
            lines.append("")
            lines.append("**Mechanical checks:**")
            for chk in checks:
                if isinstance(chk, dict):
                    name = _inert_cell(chk.get("name", "check"), 80)
                    pat = _inert_cell(chk.get("pattern", ""), 120)
                    thr = chk.get("threshold", "")
                    lines.append(f"- **{name}** (`{pat}`, threshold: `{thr}`)")
                else:
                    lines.append(f"- {_inert_cell(str(chk), 200)}")
        lines.append("<!-- AGENTTEAMS:END deviation_catalog_ref -->")
        blocks.append("\n".join(lines))
    if not blocks:
        return ""
    return "\n\n" + "\n\n".join(blocks)


def format_style_guardian_style_rules_section(style_rules: Any) -> str:
    """Render conditional ``style_rules`` bullets for ``style-guardian`` (#392 Item 3).

    Returns ``""`` when ``style_rules`` is unset or empty.
    """
    if not isinstance(style_rules, list):
        return ""
    cleaned = [_inert_cell(r, 240) for r in style_rules if isinstance(r, str) and r.strip()]
    if not cleaned:
        return ""
    lines = [
        "<!-- AGENTTEAMS:BEGIN project_style_rules v=1 -->",
        "## Project Style Rules",
        "",
        *[f"- {rule}" for rule in cleaned],
        "<!-- AGENTTEAMS:END project_style_rules -->",
    ]
    return "\n\n" + "\n".join(lines)


def format_style_guardian_deviation_catalog(vg: dict[str, Any]) -> str:
    """Render the numbered E/A/V deviation-catalog contract (#392 Item 4).

    Tie-break rule: ``E > A > V``; severity is compared within a series.
    When the project supplies ``voice_governance.deviation_catalog``, ONLY the project's codes
    appear (replacing the default A-series). When ``deviation_catalog_ref`` is set without inline
    rows, points to the project catalog instead of emitting default A-series rows. Otherwise ships
    the generic default A-series (`A-01`..`A-05`).
    """
    order = vg.get("priority_order") or ["E", "A", "V"]
    tie_break = " > ".join(order)
    lines = [
        "## Deviation Catalog Contract",
        "",
        f"**Series precedence:** `{tie_break}` (tie-break: compare series first, then severity within the same series).",
        "",
    ]
    project_rows = vg.get("deviation_catalog") or []
    dev_ref = vg.get("deviation_catalog_ref")
    if project_rows:
        lines.extend([
            "| Code | Series | Pattern | Severity | Anchor |",
            "|---|---|---|---|---|",
        ])
        for row in project_rows:
            lines.append(
                f"| `{_inert_cell(row['code'], 32)}` | `{_inert_cell(row['series'], 8)}` | "
                f"{_inert_cell(row['pattern'], 200)} | `{_inert_cell(row['severity'], 16)}` | "
                f"{_inert_cell(row.get('anchor') or '—', 100)} |"
            )
    elif dev_ref:
        lines.append(
            f"Project deviation catalog defined in `{_inert_cell(dev_ref, 200)}` (overrides the default A-series)."
        )
    else:
        lines.extend([
            "| Code | Series | Pattern | Severity | Anchor |",
            "|---|---|---|---|---|",
        ])
        for row in DEFAULT_A_SERIES_CATALOG:
            lines.append(
                f"| `{row['code']}` | `{row['series']}` | {row['pattern']} | `{row['severity']}` | {row['anchor']} |"
            )
    return "\n".join(lines)


def format_quality_auditor_taxonomy_extension(taxonomy_ref: Any) -> str:
    """Render optional ``quality-auditor`` project extension taxonomy hook (#392 Item 10).

    Returns ``""`` when unset so default output is byte-identical to today.
    """
    if not isinstance(taxonomy_ref, str) or not taxonomy_ref.strip():
        return ""
    ref = _inert_cell(taxonomy_ref.strip(), 200)
    return (
        "\n\n### Project Extension Taxonomy\n\n"
        f"- **Extension reference:** `{ref}` — load project-specific critic codes from this reference "
        "table and apply them alongside the Q-codes above.\n"
        "- **Boundary with `@style-guardian`:** Project extension codes cover structural, logical, and "
        "prose-defect taxonomy only; AI-tell and voice-fidelity deviations (E/A/V series) remain "
        "exclusively under `@style-guardian`."
    )


def parse_source_repositories_table(body: str) -> list[dict[str, str]]:
    """Parse Markdown ``## Source Repositories`` table rows, skipping header and separator (#392 Item 11b)."""
    rows: list[dict[str, str]] = []
    data_lines = [ln.strip() for ln in body.splitlines() if ln.strip().startswith("|")]
    if not data_lines:
        return rows
    header_seen = False
    for line in data_lines:
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or all(not c for c in cells):
            continue
        if all(_SEPARATOR_CELL_RE.match(c) for c in cells if c):
            header_seen = True
            continue
        if not header_seen:
            # First non-separator row in a Markdown table is the header row; skip it.
            header_seen = True
            continue
        name = cells[0].strip("`* ")
        path = cells[1].strip("` ") if len(cells) > 1 else ""
        role = cells[2].strip() if len(cells) > 2 else ""
        notes = cells[3].strip() if len(cells) > 3 else ""
        if not name and not path:
            continue
        entry: dict[str, str] = {"path": path or name}
        if name:
            entry["name"] = name
        if role:
            entry["role"] = role
        if notes:
            entry["notes"] = notes
        rows.append(entry)
    return rows


def parse_voice_governance_markdown(body: str) -> dict[str, Any]:
    """Parse a Markdown ``## Voice Governance`` section into a ``voice_governance`` brief dict (#392 Item 2)."""
    vg: dict[str, Any] = {}
    cal_sources: list[dict[str, str]] = []
    mech_checks: list[str] = []
    in_checks = False
    table_header_seen = False

    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(_SEPARATOR_CELL_RE.match(c) for c in cells if c):
                table_header_seen = True
                continue
            if not table_header_seen:
                table_header_seen = True
                continue
            if cells and cells[0]:
                cal_sources.append({
                    "path": cells[0].strip("` "),
                    "features": cells[1].strip() if len(cells) > 1 else "",
                })
            continue
        m = re.match(r"^(?:[-*]\s+)?(?:\*\*)?(profile(?:_ref)?|deviation[ _]catalog(?:_ref)?|priority[ _]order|mechanical[ _]checks)(?:\*\*)?\s*:\s*(?:\*\*)?\s*(.*)$", line, re.IGNORECASE)
        if m:
            key = m.group(1).lower().replace(" ", "_")
            val = m.group(2).strip().strip("`*").strip()
            in_checks = key == "mechanical_checks"
            if key in ("profile", "profile_ref") and val:
                vg["profile_ref"] = val
            elif key in ("deviation_catalog", "deviation_catalog_ref") and val:
                vg["deviation_catalog_ref"] = val
            elif key == "priority_order" and val:
                vg["priority_order"] = [p.strip() for p in re.split(r"[>,]", val) if p.strip()]
            elif key == "mechanical_checks" and val:
                mech_checks.extend(p.strip() for p in val.split(",") if p.strip())
            continue
        if in_checks and re.match(r"^[-*+]\s+", line):
            mech_checks.append(re.sub(r"^[-*+]\s+", "", line).strip())
        elif "mechanical" in low and line.startswith("#"):
            in_checks = True

    if cal_sources:
        vg["calibration_sources"] = cal_sources
    if mech_checks:
        vg["mechanical_checks"] = mech_checks
    return vg


#: Allowed top-level keys inside ``voice_governance`` (mirrors project-description.schema.json).
VOICE_GOVERNANCE_KEYS: frozenset[str] = frozenset({
    "profile_ref",
    "calibration_sources",
    "deviation_catalog_ref",
    "deviation_catalog",
    "priority_order",
    "mechanical_checks",
})


def validate_voice_governance_keys(raw: Any) -> list[str]:
    """Return validation errors if ``voice_governance`` is not an object or has unknown subkeys."""
    if raw is None:
        return []
    if not isinstance(raw, dict):
        return ["voice_governance must be an object"]
    unknown = sorted(set(raw.keys()) - VOICE_GOVERNANCE_KEYS)
    if unknown:
        return [f"voice_governance contains unknown key(s): {', '.join(unknown)}"]
    return []


def archetype_selection_reasons(
    description: dict[str, Any],
    archetypes: list[str],
    *,
    description_text: str,
    triggers: list[tuple[list[str], str]],
    contains_keyword: Any,
) -> dict[str, str]:
    """Return why each selected archetype was chosen (explicit or keyword match) (#392 Item 8)."""
    explicit = set(description.get("selected_archetypes") or [])
    text = description_text.lower()
    reasons: dict[str, str] = {}
    for slug in archetypes:
        if slug in explicit:
            reasons[slug] = "explicit: selected_archetypes"
            continue
        matched: list[str] = []
        for keywords, target in triggers:
            if target != slug:
                continue
            if keywords == ["*"]:
                matched = ["always-included"]
                break
            hits = [kw for kw in keywords if contains_keyword(text, kw)]
            if hits:
                matched = hits
                break
        if matched:
            reasons[slug] = "always-included" if matched == ["always-included"] else f"keyword: {', '.join(matched)}"
    return reasons


def text_governance_placeholders(description: dict[str, Any], vg: dict[str, Any]) -> dict[str, str]:
    """Return all #392 text-governance & adopted-roster placeholder values for ``analyze.build_manifest``."""
    return {
        "ADOPTED_AGENT_ROSTER_SECTION": "",
        "STYLE_GUARDIAN_CALIBRATION_SECTION": format_style_guardian_calibration_section(vg),
        "STYLE_GUARDIAN_STYLE_RULES_SECTION": format_style_guardian_style_rules_section(
            description.get("style_rules")
        ),
        "STYLE_GUARDIAN_DEVIATION_CATALOG": format_style_guardian_deviation_catalog(vg),
        "QUALITY_AUDITOR_TAXONOMY_EXTENSION": format_quality_auditor_taxonomy_extension(
            description.get("quality_auditor_taxonomy_ref")
        ),
    }


def attach_text_governance_manifest(
    manifest: dict[str, Any],
    description: dict[str, Any],
    archetypes: list[str],
    *,
    vg: dict[str, Any],
    style_reference_path: str | None,
    description_text: str,
    triggers: list[tuple[list[str], str]],
    contains_keyword: Any,
) -> None:
    """Attach #392 manifest fields (voice_governance, archetype_selection_reasons, selection_warnings)."""
    if vg:
        manifest["voice_governance"] = vg
    reasons = archetype_selection_reasons(
        description, archetypes, description_text=description_text,
        triggers=triggers, contains_keyword=contains_keyword,
    )
    if reasons:
        manifest["archetype_selection_reasons"] = reasons
    style_rules = description.get("style_rules")
    has_payload = bool(
        (isinstance(style_reference_path, str) and style_reference_path.strip())
        or vg
        or (isinstance(style_rules, list) and any(isinstance(r, str) and r.strip() for r in style_rules))
    )
    if "style-guardian" in archetypes and not has_payload:
        manifest["selection_warnings"] = ["style-guardian selected without a style payload"]
