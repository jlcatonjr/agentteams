"""control_plane_field.py — the brief field ``control_plane_protect``.

``write_policy: "orchestrator-only"`` scoped by ``write_policy_frameworks`` leaves a natively rendered framework outside
the list without the R1 control-plane write protection, while a hub sync of the same brief protects it
(``multi_sync._read_brief_privilege``). The opt-in field ``control_plane_protect: true`` turns the protection on for
every framework this brief renders, without the orchestrator-only tool narrowing.

Security conditions (``@security`` design review, CONDITIONAL PASS):

* The field only ever adds protection: it is read with ``is True``, ``false`` behaves exactly like absent, and no
  caller assigns the brief's value over a flag another switch set.
* A value that is not a JSON boolean is refused (``ValueError`` naming the field) at manifest build and in hub sync.
* A brief cannot reach the internal sync key (``_control_plane_protect.SYNC_PROTECT_KEY``): nothing here or in the
  callers copies brief keys into a manifest wholesale.

Also the ``--doctor`` notices for the field (:func:`doctor_lines`). Stdlib only.
"""

from __future__ import annotations

from typing import Any

#: The brief and team-manifest key.
FIELD = "control_plane_protect"

#: Frameworks whose sandbox emitters write a control-plane deny rule (Grok's profile cannot deny a write without the
#: read, so Grok gets none; Copilot has no session sandbox emitter).
_RULE_FRAMEWORKS = frozenset({"claude", "goose", "codex"})


def checked_value(brief: dict[str, Any]) -> bool:
    """Return whether ``brief`` sets ``control_plane_protect: true``, refusing any value that is not a JSON boolean.

    Args:
        brief: The project brief (raw or normalized).

    Returns:
        True only when the field is the boolean ``true``; False when it is absent or ``false``.

    Raises:
        ValueError: The field is present with a value that is not a boolean (``"true"``, ``0``, ``1``, ``null``...).
    """
    if FIELD not in brief:
        return False
    value = brief[FIELD]
    if type(value) is not bool:  # bool only: 0/1 are ints, and an int is not a JSON boolean
        raise ValueError(f"{FIELD} must be a JSON boolean (true or false), not {value!r}")
    return value is True


def manifest_fields(brief: dict[str, Any]) -> dict[str, Any]:
    """Return the manifest entry for the field: ``{"control_plane_protect": True}`` when set, else ``{}``.

    Absent and ``false`` give the same (empty) result, so a manifest without the field stays byte-identical.

    Args:
        brief: The project brief.

    Returns:
        The entries to merge into the team manifest.

    Raises:
        ValueError: As :func:`checked_value`.
    """
    return {FIELD: True} if checked_value(brief) else {}


def _sandbox_requested(brief: dict[str, Any]) -> bool:
    """Whether the brief asks for an OS sandbox (``sandbox_state.os_sandbox_requested``)."""
    from agentteams.host_features import validate_privilege_profile  # deferred: both import analyze-side modules
    from agentteams.sandbox_state import os_sandbox_requested

    posture = {k: brief[k] for k in ("os_sandbox", "host_features") if brief.get(k) is not None}
    posture["privilege_profile"] = validate_privilege_profile(brief.get("privilege_profile"))
    return os_sandbox_requested(posture)


def doctor_lines(brief: dict[str, Any], frameworks: list[str]) -> list[str]:
    """Return the ``--doctor`` notices for the field (WARN / INFO lines; never a FAIL).

    * ``write_policy: "orchestrator-only"`` scoped away from a framework rendered here, with the field not set: that
      framework's control plane is unprotected natively, though hub sync would protect it.
    * The field is set but no OS sandbox is requested: it has no effect.
    * The field is set on a framework the orchestrator-only runner does not cover: in-session edits to agent files
      and ``.agentteams/`` are denied (advisory where no rule is emitted, e.g. Grok).

    Args:
        brief: The project brief (``{}`` when there is none).
        frameworks: The framework ids rendered in this project.

    Returns:
        The report lines (empty when nothing applies).

    Raises:
        ValueError: A non-boolean field, or an invalid ``privilege_profile`` / ``os_sandbox``.
    """
    on = checked_value(brief)
    orch = brief.get("write_policy") == "orchestrator-only"
    scoped = brief.get("write_policy_frameworks")
    scoped = scoped if isinstance(scoped, list) else None
    covered = {fw for fw in frameworks if orch and (scoped is None or fw in scoped)}
    lines: list[str] = []
    if not on and orch and scoped is not None:
        for fw in frameworks:
            if fw not in scoped:
                lines.append(f"  !  WARN {fw}: write_policy \"orchestrator-only\" is scoped to {', '.join(scoped)}, so "
                             f"the {fw} render has no control-plane write protection natively, though a hub sync would "
                             f"protect it; set \"{FIELD}\": true in the brief to protect it")
    if not on:
        return lines
    if not _sandbox_requested(brief):
        return [*lines, f"  !  WARN \"{FIELD}\": true has no effect: the brief requests no OS sandbox (a cooperative "
                        "team), and the protection is emitted only with the sandbox"]
    for fw in frameworks:
        if fw in covered:
            continue
        if fw == "codex":
            lines.append(f"  ℹ  {fw}: \"{FIELD}\" changes nothing here: the confined runner already protects .agentteams")
        elif fw in _RULE_FRAMEWORKS:
            lines.append(f"  ℹ  {fw}: \"{FIELD}\" emits deny rules for agent files and .agentteams/, in effect once the "
                         "emitted settings are merged or the profile is wired (`agentteams --check-wiring`); agent "
                         "files then change only through `agentteams --update` run outside the session")
        else:
            lines.append(f"  ℹ  {fw}: \"{FIELD}\" is advisory here: no deny rule is emitted for this framework")
    return lines


__all__ = ["FIELD", "checked_value", "doctor_lines", "manifest_fields"]
