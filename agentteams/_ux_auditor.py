"""ux-auditor archetype selection and conditional placeholder helpers."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

#: Tight UI/application surface cues requiring co-occurrence with an interaction/user cue
#: within the same brief unit. Deliberately excludes bare "ui", "ux", "html", "report",
#: "cli", and "gui" so CLI-only, report-only, and notebook/simulation-script projects stay
#: opt-in via the schema-backed ``user_facing_surfaces`` field.
_UX_SURFACE_KEYWORDS: tuple[str, ...] = (
    "web app", "web application", "web interface", "desktop app", "desktop application",
    "mobile app", "mobile application", "frontend", "front-end", "user interface",
    "graphical interface", "graphical user interface", "dashboard", "browser extension",
    "screen reader", "wcag",
)

_UX_INTERACTION_KEYWORDS: tuple[str, ...] = (
    "user", "screen", "dialog", "form", "navigation", "layout", "button", "widget",
    "interactive", "accessibility", "usability", "onboarding", "visitor",
    "student", "learner", "child", "children", "patient", "customer",
)


def has_user_facing_surfaces_opt_in(description: dict[str, Any]) -> bool | None:
    """Return True if brief opts in via ``user_facing_surfaces``, False if disabled, None if absent."""
    if "user_facing_surfaces" not in description:
        return None
    val = description.get("user_facing_surfaces")
    if isinstance(val, bool):
        return val
    if isinstance(val, list):
        return any(isinstance(item, str) and item.strip() for item in val)
    return False


def _brief_units(description: dict[str, Any]) -> list[str]:
    """Return lowercased text blocks so keyword co-occurrence stays scoped per unit."""
    units: list[str] = []
    project_parts: list[str] = []
    for key in ("project_goal", "output_format"):
        val = description.get(key)
        if isinstance(val, str) and val.strip():
            project_parts.append(val)
    deliverables = description.get("deliverables")
    if isinstance(deliverables, list):
        project_parts.extend(str(item) for item in deliverables if isinstance(item, str) and item.strip())
    if project_parts:
        units.append(" ".join(project_parts).lower())

    components = description.get("components")
    if isinstance(components, list):
        for comp in components:
            if not isinstance(comp, dict):
                continue
            comp_parts: list[str] = []
            for key in ("name", "description"):
                val = comp.get(key)
                if isinstance(val, str) and val.strip():
                    comp_parts.append(val)
            sections = comp.get("sections")
            if isinstance(sections, list):
                comp_parts.extend(str(s) for s in sections if isinstance(s, str) and s.strip())
            if comp_parts:
                units.append(" ".join(comp_parts).lower())
    return units


def should_select_ux_auditor(
    description: dict[str, Any],
    *,
    contains_keyword: Callable[[str, str], bool],
) -> bool:
    """Return True when the brief declares ``user_facing_surfaces`` or matches per-unit UI cues."""
    opt_in = has_user_facing_surfaces_opt_in(description)
    if opt_in is not None:
        return opt_in
    for unit in _brief_units(description):
        has_surface = any(contains_keyword(unit, kw) for kw in _UX_SURFACE_KEYWORDS)
        has_interaction = any(contains_keyword(unit, kw) for kw in _UX_INTERACTION_KEYWORDS)
        if has_surface and has_interaction:
            return True
    return False


def placeholders(archetypes: list[str]) -> dict[str, str]:
    """Return conditional ux-auditor placeholders (all empty when ``ux-auditor`` is not selected)."""
    if "ux-auditor" not in archetypes:
        return {
            "UX_AUDITOR_ROUTING_ROWS": "",
            "UX_BRIEF_MANIFEST_ROW": "",
            "UX_BRIEF_SECTION": "",
            "UX_AUDIT_WF1_NOTE": "",
            "UX_AUDIT_GATE_SECTION": "",
            "UX_AUDITOR_TERSE_ROLE": "",
        }
    return {
        "UX_AUDITOR_ROUTING_ROWS": (
            "\n| User experience and accessibility audit | `@ux-auditor` "
            "| User-facing surfaces, feature inventory, experiential-UX catalogue "
            "(`references/experiential-ux.reference.md`) |"
        ),
        "UX_BRIEF_MANIFEST_ROW": "\n| ux_brief             | FENCED        | Conditional UX brief (ux-auditor)  |",
        "UX_BRIEF_SECTION": (
            "\n\n<!-- AGENTTEAMS:BEGIN ux_brief v=1 -->\n"
            "### User-facing components\n\n"
            "When the component is something a person reads or operates (a screen, a generated report, a\n"
            "command-line prompt, an error message, a notification), the Component Brief also states:\n\n"
            "1. **Users:** who, how often, how skilled in the task; whether children are likely users; whether use\n"
            "   is joint or mandated.\n"
            "2. **Context profile** from `references/experiential-ux.reference.md` §4, with the reason.\n"
            "3. **Signal budget** for the surface: how many attention-demanding signals it may emit.\n"
            "4. **Patterns in scope:** the catalogue IDs that apply, taken from the build checklist (reference §6)\n"
            "   for the phases this component covers. Always include `XA-01`, `XA-02`, `XS-04` and `XS-09`.\n"
            "5. **Shared vocabulary:** the labels, severity scheme and section order this component must reuse\n"
            "   from existing surfaces, so that one idea has one name and one rendering.\n"
            "6. **Delivery note:** the producer lists each pattern ID in scope and where it is met. An ID that\n"
            "   could not be met is reported, not dropped.\n\n"
            "The brief asks for no decoration, sound, motion or game element beyond what the chosen context\n"
            "profile and the catalogue allow. Where the profile allows one (for example matched sound in a\n"
            "children's learning product, or a quiet informative sound a user has switched on), the brief names\n"
            "the pattern that permits it (`XS-01`, `XS-11`, `XS-12`, `XM-03`, `XM-04`).\n"
            "<!-- AGENTTEAMS:END ux_brief -->"
        ),
        "UX_AUDIT_WF1_NOTE": (
            "\n\n**UX audit (Workflows 1 and 2).** When a Workflow 1 deliverable creates or changes a "
            "user-facing surface, apply the UX audit gate below Workflow 2 after step 4 and before step 8."
        ),
        "UX_AUDIT_GATE_SECTION": (
            "\n\n**UX audit.** *(Workflows 1 and 2.)* When a plan creates or changes a user-facing surface, "
            "add a step for `@ux-auditor`\n"
            "after the producer's step and before the closing consistency check.\n\n"
            "- A fail in an `XA` pattern that rests on a WCAG 2.2 Level A or AA criterion is severity S1 and is\n"
            "  reported to the operator before the plan closes.\n"
            "- An `XE` finding, or any finding that involves personal data, goes to `@security`. A `@security`\n"
            "  HALT on it stops the plan (C-2). An unresolved CONDITIONAL PASS on it blocks plan closeout. Either\n"
            "  is recorded in `references/security-decisions.log.csv`.\n"
            "- **Interim cap.** Until a person has verified the quoted codes behind `XE-01` to `XE-05` (the\n"
            "  reference's provenance note says whether that has happened), a fail in those patterns is rated at\n"
            "  most S2. The routing to `@security` above does not depend on the severity.\n"
            "- An unresolved finding at S2 under the reference's rule 6 (`XS-09` in a report or view about\n"
            "  people or risk) is also reported to the operator before the plan closes.\n"
            "- Every other finding is advisory.\n\n"
            "The UX auditor is not run on plans that touch no user-facing surface, and is never a per-change gate.\n"
            "The first audit of a product starts with the full feature inventory; later audits may reuse it and\n"
            "re-inventory only what the plan touches."
        ),
        "UX_AUDITOR_TERSE_ROLE": ", `@ux-auditor`",
    }
