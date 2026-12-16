"""
drift.py — Detect template-to-instance drift in generated agent teams.

Compares current template hashes against those recorded in build-log.json
at generation time, and reports which agent files need re-rendering.

Drift has two independent dimensions:

  Content drift  — a template's text has changed since the last build.
                   Detected via template_hashes in the build-log.
                   Resolved by: re-rendering affected output files.

  Structural drift — the set of planned output files has changed.
                     Detected by diff-ing output_files_map (v1.2+) against
                     the current manifest's output_files.
                     Resolved by: adding new files, reporting removed files.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

#: ``origin`` of a projection marker (``projection_marker.INTEROP_ORIGIN``): an interop /
#: multi_sync projection's build-log, with EMPTY ``template_hashes``. It authorises nothing.
INTEROP_ORIGIN = "interop"

#: The explicit verdict every reader gives an interop marker instead of "current"/"clean".
INTEROP_UNVERIFIABLE = "unverifiable (interop projection: no template hashes)"


def is_interop_marker(build_log: Any) -> bool:
    """Return True when ``build_log`` is an ``origin: "interop"`` projection marker.

    Such a marker records what a projection wrote, never a template baseline, so it must not
    yield a freshness/drift "current" verdict or authorise an overwrite (security cond 13).

    Args:
        build_log: A parsed build-log (any JSON value).

    Returns:
        True for a dict whose ``origin`` is :data:`INTEROP_ORIGIN`.
    """
    return isinstance(build_log, dict) and build_log.get("origin") == INTEROP_ORIGIN


def native_baseline(build_log: dict[str, Any], agents_dir: Path) -> dict[str, Any]:
    """Return ``build_log`` as an ``--update`` baseline: ``{}`` (with a notice) for an interop marker.

    Args:
        build_log: The loaded build-log (``{}`` when there is none).
        agents_dir: The team's agents dir (named in the notice).

    Returns:
        ``build_log`` unchanged, or ``{}`` when it is an interop projection marker (cond 13).
    """
    if not is_interop_marker(build_log):
        return build_log
    print(f"  ·  {agents_dir}/references/build-log.json is an interop projection marker "
          f"({INTEROP_UNVERIFIABLE}): treated as no prior build.")
    return {}


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

class DriftReport:
    """Results of a content-drift detection run."""

    def __init__(self) -> None:
        self.changed_templates: list[dict[str, str]] = []
        self.missing_templates: list[str] = []
        self.new_templates: list[str] = []
        self.unchanged: list[str] = []
        #: Set (to :data:`INTEROP_UNVERIFIABLE`) when the build-log cannot be compared at all.
        self.unverifiable: str | None = None

    @property
    def has_drift(self) -> bool:
        """Return True if any templates have changed since last generation."""
        return bool(self.changed_templates or self.missing_templates)

    @property
    def affected_output_files(self) -> list[str]:
        """Return output file paths affected by drifted templates."""
        return [entry["output_file"] for entry in self.changed_templates]


class StructuralDiffReport:
    """Results of a structural diff between a build-log and a current manifest.

    Attributes:
        added_files:     Files in the new manifest that were not in the old log.
        removed_files:   Files in the old log that are absent from the new manifest.
        drifted_files:   Files present in both but whose template hash has changed.
        unchanged_files: Files present in both with the same template hash.
        team_membership_changed: True when agent_slug_list differs between old and new.
        legacy_log:      True when build-log predates schema v1.2 (no output_files_map).
    """

    def __init__(self) -> None:
        self.added_files: list[dict[str, Any]] = []
        self.removed_files: list[dict[str, Any]] = []
        self.drifted_files: list[dict[str, Any]] = []
        self.unchanged_files: list[dict[str, Any]] = []
        self.team_membership_changed: bool = False
        self.manifest_changed: bool = False
        self.legacy_log: bool = False

    @property
    def has_changes(self) -> bool:
        """Return True if any structural or content changes require action."""
        return bool(
            self.added_files
            or self.drifted_files
            or self.team_membership_changed
        )

    @property
    def update_files(self) -> list[dict[str, Any]]:
        """Return all file entries that need to be written (added + drifted)."""
        return self.added_files + self.drifted_files


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------

def load_build_log(agents_dir: Path) -> dict[str, Any]:
    """Load build-log.json from an agents directory.

    Args:
        agents_dir: Path to the .github/agents/ directory.

    Returns:
        Parsed build-log.json dict.

    Raises:
        FileNotFoundError: If build-log.json does not exist.
        ValueError:        If build-log.json is malformed.
    """
    log_path = agents_dir / "references" / "build-log.json"
    if not log_path.exists():
        raise FileNotFoundError(
            f"No build-log.json found at {log_path}. "
            "Run build_team.py first to generate the agent team."
        )
    try:
        data = json.loads(log_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed build-log.json: {exc}") from exc

    return data


def detect_drift(
    agents_dir: Path,
    templates_dir: Path,
    *,
    build_log: dict[str, Any] | None = None,
) -> DriftReport:
    """Compare current template hashes against the build log.

    Args:
        agents_dir:    Path to the .github/agents/ directory containing build-log.json.
        templates_dir: Path to the templates/ directory with current templates.
        build_log:     Pre-loaded build log dict. If None, loaded from agents_dir.

    Returns:
        DriftReport with details of changed, missing, and new templates.
    """
    if build_log is None:
        build_log = load_build_log(agents_dir)

    if is_interop_marker(build_log):
        report = DriftReport()
        report.unverifiable = INTEROP_UNVERIFIABLE  # never "no drift": nothing to compare
        return report

    recorded_hashes: dict[str, str] = build_log.get("template_hashes", {})
    output_files: list[dict[str, Any]] = build_log.get("output_files_map", [])

    # Build template→output_file mapping from the build log's file list
    # We reconstruct by checking which output file each template would produce
    template_to_output = _build_template_output_map(build_log)

    report = DriftReport()

    if not recorded_hashes:
        # Build log predates hash tracking (schema_version 1.0)
        # All templates are treated as potentially drifted
        report.changed_templates = [
            {"template": tpl, "output_file": template_to_output.get(tpl, "unknown"), "reason": "no recorded hash (legacy build log)"}
            for tpl in _discover_used_templates(build_log, templates_dir)
        ]
        return report

    # Check each recorded template
    for template_rel, recorded_hash in recorded_hashes.items():
        full_path = templates_dir / template_rel
        if not full_path.exists():
            report.missing_templates.append(template_rel)
            continue

        current_hash = hashlib.sha256(full_path.read_bytes()).hexdigest()[:16]
        if current_hash != recorded_hash:
            report.changed_templates.append({
                "template": template_rel,
                "output_file": template_to_output.get(template_rel, "unknown"),
                "recorded_hash": recorded_hash,
                "current_hash": current_hash,
                "reason": "template content changed",
            })
        else:
            report.unchanged.append(template_rel)

    # Check for newly referenced templates that weren't in the build log.
    # Repo-global template additions are not drift for an existing team unless
    # this team's build log or output map indicates that the team should use them.
    for rel in _discover_used_templates(build_log, templates_dir):
        if rel not in recorded_hashes:
            report.new_templates.append(rel)

    return report


def print_drift_report(report: DriftReport) -> None:
    """Print a human-readable drift report to stdout.

    Args:
        report: DriftReport from detect_drift().
    """
    if report.unverifiable:
        print(f"Drift: {report.unverifiable}. This team was written by an interop projection; "
              "refresh it by re-running that projection (agentteams --interop-from <source> "
              "--framework <fw> --output <project> --overwrite), or generate it natively.")
        return
    if not report.has_drift and not report.new_templates:
        print("No drift detected. All templates match the last build.")
        return

    if report.changed_templates:
        print(f"\n  Changed templates ({len(report.changed_templates)}):")
        for entry in report.changed_templates:
            print(f"    {entry['template']} → {entry['output_file']}")
            print(f"      Reason: {entry['reason']}")

    if report.missing_templates:
        print(f"\n  Missing templates ({len(report.missing_templates)}):")
        for tpl in report.missing_templates:
            print(f"    {tpl} (template file deleted)")

    if report.new_templates:
        print(f"\n  New templates ({len(report.new_templates)}):")
        for tpl in report.new_templates:
            print(f"    {tpl} (not in build log)")

    print(f"\n  Unchanged: {len(report.unchanged)} template(s)")

    if report.has_drift:
        print("\n  Run `python build_team.py --update` to re-render drifted files.")


def compute_structural_diff(
    old_log: dict[str, Any],
    new_manifest: dict[str, Any],
    templates_dir: Path,
) -> StructuralDiffReport:
    """Diff a build-log against a freshly-computed manifest to find structural changes.

    Detects three categories of change:

    - **Added**: files in the new manifest that are absent from the old log.
    - **Removed**: files in the old log that are absent from the new manifest.
    - **Drifted**: files present in both whose template hash differs from the
      hash recorded in the build-log (or whose template was previously unknown).

    Also sets ``team_membership_changed`` when the agent slug lists differ, which
    forces ``copilot-instructions.md`` to be re-rendered regardless of template hash.

    Args:
        old_log:       Parsed build-log.json from the existing agents directory.
        new_manifest:  Manifest produced by analyze.build_manifest() for the same project.
        templates_dir: Path to the templates/ directory (used for current hash computation).

    Returns:
        StructuralDiffReport classifying every planned output file.
    """
    report = StructuralDiffReport()

    # -----------------------------------------------------------------------
    # Legacy log (schema < 1.2): no output_files_map recorded.
    # Fall back to files_written for a best-effort removed-file list.
    # Treat all new-manifest files as additions (safe: emit is idempotent).
    # -----------------------------------------------------------------------
    old_files_map: list[dict[str, Any]] = old_log.get("output_files_map", [])
    if not old_files_map:
        report.legacy_log = True
        old_written = set(Path(f).name for f in old_log.get("files_written", []))
        for entry in new_manifest.get("output_files", []):
            file_name = Path(entry["path"]).name
            if file_name not in old_written:
                report.added_files.append(dict(entry))
            else:
                report.drifted_files.append(dict(entry))
        # team membership is always considered changed for legacy logs
        report.team_membership_changed = True
        return report

    # -----------------------------------------------------------------------
    # Standard diff (schema v1.2+)
    # -----------------------------------------------------------------------
    old_by_path: dict[str, dict[str, Any]] = {f["path"]: f for f in old_files_map}
    new_by_path: dict[str, dict[str, Any]] = {
        f["path"]: f for f in new_manifest.get("output_files", [])
    }

    # Build current template-hash lookup (same logic as detect_drift)
    recorded_hashes: dict[str, str] = old_log.get("template_hashes", {})

    for path, new_entry in new_by_path.items():
        if path not in old_by_path:
            report.added_files.append(dict(new_entry))
        else:
            old_entry = old_by_path[path]
            template_rel = new_entry.get("template", "")
            # Re-render if the template file itself changed since last build
            if template_rel and template_rel in recorded_hashes:
                tpl_path = templates_dir / template_rel
                if tpl_path.exists():
                    current_hash = hashlib.sha256(tpl_path.read_bytes()).hexdigest()[:16]
                    if current_hash != recorded_hashes[template_rel]:
                        entry = dict(new_entry)
                        entry["_reason"] = "template content changed"
                        report.drifted_files.append(entry)
                        continue
                else:
                    # Template is gone — still re-render so fallback logic kicks in
                    entry = dict(new_entry)
                    entry["_reason"] = "template file missing"
                    report.drifted_files.append(entry)
                    continue
            elif template_rel and template_rel not in recorded_hashes:
                # Template wasn't tracked before — treat as drifted to be safe
                entry = dict(new_entry)
                entry["_reason"] = "template not previously tracked"
                report.drifted_files.append(entry)
                continue
            report.unchanged_files.append(dict(new_entry))

    for path, old_entry in old_by_path.items():
        if path not in new_by_path:
            report.removed_files.append(dict(old_entry))

    # -----------------------------------------------------------------------
    # Team membership check: force copilot-instructions re-render when the
    # agent slug list has changed even if the template hash is the same.
    # -----------------------------------------------------------------------
    old_slugs = old_log.get("agent_slug_list", [])
    new_slugs = new_manifest.get("agent_slug_list", [])
    if sorted(old_slugs) != sorted(new_slugs):
        report.team_membership_changed = True
        # Move copilot-instructions from unchanged → drifted
        framework = new_manifest.get("framework", "copilot-vscode")
        # The adapter owns the instructions location (CLAUDE.md, the repo-root AGENTS.md for
        # goose/codex/grok, …); a hard-coded pair mis-tracked every AGENTS.md target.
        from agentteams.frameworks.format_spec import COPILOT_INSTRUCTIONS_FILENAME
        from agentteams.frameworks.registry import FRAMEWORKS

        generic = f"../{COPILOT_INSTRUCTIONS_FILENAME}"
        adapter_cls = FRAMEWORKS.get(framework)
        instructions_path = (adapter_cls().finalize_output_path(generic, "instructions")
                             if adapter_cls else generic)
        report.unchanged_files = [
            f for f in report.unchanged_files if f["path"] != instructions_path
        ]
        # Add to drifted only if it's not already there
        already_drifted = {f["path"] for f in report.drifted_files}
        if instructions_path not in already_drifted:
            instr_entry = new_by_path.get(
                instructions_path,
                {"path": instructions_path, "template": "copilot-instructions.template.md", "type": "instructions"},
            )
            entry = dict(instr_entry)
            entry["_reason"] = "team membership changed"
            report.drifted_files.append(entry)

    # -----------------------------------------------------------------------
    # Manifest drift: a brief/config change can alter rendered content without
    # changing template hashes or file structure. Promote unchanged files into
    # the drifted set when the manifest fingerprint changes OR when the
    # fingerprint algorithm version has been bumped (see
    # ``FINGERPRINT_ALGO_VERSION``). A bumped algo version means the function
    # that computes fingerprints has changed semantics, so old fingerprints
    # are not comparable — treat as a forced re-evaluation.
    # -----------------------------------------------------------------------
    old_fingerprint = old_log.get("manifest_fingerprint")
    new_fingerprint = compute_manifest_fingerprint(new_manifest)
    old_algo_version = old_log.get("fingerprint_algo_version")
    algo_bumped = (
        old_algo_version is not None
        and old_algo_version != FINGERPRINT_ALGO_VERSION
    )
    if old_fingerprint != new_fingerprint or algo_bumped:
        report.manifest_changed = True
        if algo_bumped:
            reason = "fingerprint algo version bumped"
        elif old_fingerprint:
            reason = "manifest values changed"
        else:
            reason = "manifest fingerprint unavailable"
        promoted: list[dict[str, Any]] = []
        already_flagged = {f["path"] for f in report.added_files + report.drifted_files}
        for entry in report.unchanged_files:
            if entry["path"] in already_flagged:
                continue
            refreshed = dict(entry)
            refreshed["_reason"] = reason
            promoted.append(refreshed)
        report.drifted_files.extend(promoted)
        report.unchanged_files = []

    return report


_MANIFEST_PROMOTION_REASONS = (
    "manifest values changed",
    "manifest fingerprint unavailable",
    "fingerprint algo version bumped",
)


def refine_manifest_promotion(
    report: StructuralDiffReport,
    content_matches: Callable[[str], bool],
) -> None:
    """Demote fingerprint-only promotions whose rendered content matches disk.

    ``compute_structural_diff`` promotes *every* unchanged file to drifted when
    the manifest fingerprint differs (a coarse safety net). Those promotions
    carry a manifest ``_reason`` and are, by construction, fingerprint-only —
    template/structural/team-membership drift is classified earlier and never
    reaches the promotion loop. For each such entry, if ``content_matches(path)``
    is True the file would be rewritten byte-identically, so move it back to
    ``unchanged_files``.

    ``report.manifest_changed`` is left intact (a real fingerprint delta did
    occur — useful telemetry); only the drifted/unchanged sets are corrected,
    which shrinks ``update_files`` and ``has_changes`` accordingly. Pure: no
    rendering or I/O here — the caller supplies ``content_matches``.
    """
    if not report.manifest_changed:
        return
    survivors: list[dict[str, Any]] = []
    for entry in report.drifted_files:
        if entry.get("_reason") in _MANIFEST_PROMOTION_REASONS and content_matches(
            entry["path"]
        ):
            demoted = dict(entry)
            demoted.pop("_reason", None)
            report.unchanged_files.append(demoted)
        else:
            survivors.append(entry)
    report.drifted_files = survivors


def needs_content_comparison(report: StructuralDiffReport) -> bool:
    """Whether ``--check`` must render the team and compare it with disk.

    Args:
        report: The structural diff of this run.

    Returns:
        True when files were promoted for a manifest reason (they may be demoted), or when the
        fingerprint matched and unchanged files remain to be compared (:func:`flag_content_mismatches`).
    """
    if report.manifest_changed:
        return any(e.get("_reason") in _MANIFEST_PROMOTION_REASONS for e in report.drifted_files)
    return bool(report.unchanged_files)


def flag_content_mismatches(
    report: StructuralDiffReport,
    content_matches: Callable[[str], bool],
    exempt_paths: set[str],
) -> None:
    """Move an unchanged file to drifted when its rendered content differs from disk.

    The fingerprint used to differ on every run (clock-dependent values, the disk roster), so the
    promotion comparison always ran, and it alone caught an edit inside a generated region:
    template hashes do not read the output files. With a stable fingerprint the comparison has to
    be asked for, or ``--check`` would pass a tampered file. A no-op when the manifest changed
    (:func:`refine_manifest_promotion` has compared those files already).

    Args:
        report: The structural diff; edited in place.
        content_matches: Does a path's rendered content match disk?
        exempt_paths: Live-refresh files, whose values move on every render.
    """
    if report.manifest_changed:
        return
    kept: list[dict[str, Any]] = []
    for entry in report.unchanged_files:
        if entry["path"] in exempt_paths or content_matches(entry["path"]):
            kept.append(entry)
        else:
            report.drifted_files.append({**entry, "_reason": "differs from the rendered team"})
    report.unchanged_files = kept


def print_structural_diff_report(report: StructuralDiffReport) -> None:
    """Print a human-readable structural diff report to stdout.

    Args:
        report: StructuralDiffReport from compute_structural_diff().
    """
    if report.legacy_log:
        print("  ℹ  Build-log predates schema v1.2 — using best-effort structural diff.")
    if report.manifest_changed:
        print("  ℹ  Manifest values changed since the last build — re-rendering affected files.")

    if not report.has_changes and not report.removed_files:
        print("  No structural changes detected.")
        return

    if report.added_files:
        print(f"\n  Added ({len(report.added_files)}):")
        for f in report.added_files:
            print(f"    + {f['path']}")

    if report.drifted_files:
        print(f"\n  Updated ({len(report.drifted_files)}):")
        for f in report.drifted_files:
            reason = f.get("_reason", "template changed")
            print(f"    ~ {f['path']}  ({reason})")

    if report.removed_files:
        print(f"\n  Removed ({len(report.removed_files)}) — not deleted (use --prune to remove):")
        for f in report.removed_files:
            print(f"    - {f['path']}")

    if report.unchanged_files:
        print(f"\n  Unchanged: {len(report.unchanged_files)} file(s)")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_VOLATILE_AUTO_RESOLVED_PLACEHOLDERS: frozenset[str] = frozenset([
    "SECURITY_DATA_GENERATED_AT",
    "SECURITY_SOURCE_REGISTRY",
    "SECURITY_CURRENT_THREATS_SUMMARY",
    "SECURITY_PREVENTION_PLAYBOOK",
    "SECURITY_OSV_PACKAGES_SUMMARY",
    "SECURITY_VULNERABILITY_WATCH_JSON",
    # A SHA-256 of the intel-bearing placeholders, most of them listed above, so it changes on every
    # run that refreshes them (the watch JSON carries its own generation time). Each of its inputs is
    # either excluded here or fingerprinted in its own right, so leaving the digest out hides nothing;
    # ``tests/test_round4_im_defects.py`` keeps that true.
    "SECURITY_DATA_PAYLOAD_DIGEST",
    # The snapshot's age and the fresh/stale verdict taken from it: functions of the clock and of
    # SECURITY_DATA_GENERATED_AT (above). No template renders either; the freshness gate reads them
    # from the placeholders, never from this fingerprint.
    "SECURITY_DATA_AGE_HOURS",
    "SECURITY_DATA_FRESHNESS_STATUS",
])

#: Manifest keys read from the output folder, not from the brief. ``existing_agent_slugs`` is set
#: by ``--update`` and ``--check`` only (the agent files already on disk), so a build log written
#: by generate never held it and one written by ``--update`` always did: ``--check`` then failed
#: after every update. Rule-12 trade-off, named: an agent file added or removed by hand no longer
#: forces a whole-team re-render by itself. A file whose render differs from disk is still written
#: by ``--update`` (it compares every rendered file with disk) and a deleted one is still restored.
_DISK_DERIVED_MANIFEST_KEYS: frozenset[str] = frozenset(["existing_agent_slugs"])


# Version of the manifest-fingerprint algorithm. Bump only when
# ``compute_manifest_fingerprint`` semantics change — i.e. its output would
# differ for an unchanged manifest. A bump forces a one-shot re-evaluation on
# the next ``--update`` for any consumer repo with a build-log produced by a
# prior algo version (see ``compute_structural_diff``). A pinned unit test
# asserts this value to force PR review of bumps.
FINGERPRINT_ALGO_VERSION: int = 2


def _build_template_output_map(build_log: dict[str, Any]) -> dict[str, str]:
    """Reconstruct template→output_file mapping from build log data."""
    mapping: dict[str, str] = {}
    # Use files_written list to infer mappings via slug matching
    files_written = build_log.get("files_written", [])
    template_hashes = build_log.get("template_hashes", {})

    for template_rel in template_hashes:
        # Derive expected output filename from template path
        tpl_path = Path(template_rel)
        stem = tpl_path.stem  # e.g. 'orchestrator.template'
        if stem.endswith(".template"):
            stem = stem[:-9]  # strip '.template'

        # Find matching written file
        for written in files_written:
            written_stem = Path(written).stem
            if written_stem.endswith(".agent"):
                written_stem = written_stem[:-6]
            if written_stem == stem:
                mapping[template_rel] = written
                break
        else:
            # Fallback: derive from template path
            mapping[template_rel] = f"{stem}.agent.md"

    return mapping


def compute_manifest_fingerprint(manifest: dict[str, Any]) -> str:
    """Return a stable hash for manifest values that affect rendered output.

    Args:
        manifest: Manifest produced by analyze.build_manifest().

    Returns:
        First 16 hex characters of a SHA-256 digest.

    Versioning:
        The shape of the returned digest is governed by
        ``FINGERPRINT_ALGO_VERSION``. Bump that constant only when this
        function's output would differ for an unchanged manifest (i.e. a
        semantic change to what counts as "material" for re-rendering). The
        bump triggers a one-shot re-promotion / heal on the next ``--update``
        for any consumer repo with a build-log produced by a prior algo
        version. A pinned unit test asserts the current value to force PR
        review of bumps.
    """

    def _sanitize(value: Any) -> Any:
        if isinstance(value, dict):
            cleaned: dict[str, Any] = {}
            for key, val in value.items():
                if str(key).startswith("_") or key in _DISK_DERIVED_MANIFEST_KEYS:
                    continue
                if key == "auto_resolved_placeholders" and isinstance(val, dict):
                    cleaned[key] = {
                        placeholder: _sanitize(placeholder_value)
                        for placeholder, placeholder_value in val.items()
                        if placeholder not in _VOLATILE_AUTO_RESOLVED_PLACEHOLDERS
                    }
                    continue
                cleaned[key] = _sanitize(val)
            return cleaned
        if isinstance(value, list):
            return [_sanitize(item) for item in value]
        return value

    payload = _sanitize(manifest)
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def _discover_used_templates(build_log: dict[str, Any], templates_dir: Path) -> list[str]:
    """Infer which templates were used from a legacy build log (no hashes)."""
    output_files = build_log.get("output_files_map", [])
    referenced = {
        entry.get("template", "")
        for entry in output_files
        if entry.get("template")
    }

    template_hashes = build_log.get("template_hashes", {})
    if template_hashes:
        referenced.update(template_hashes)
        return sorted(referenced)

    if referenced:
        return sorted(referenced)

    templates: list[str] = []
    for tpl_file in _iter_template_files(templates_dir):
        rel = str(tpl_file.relative_to(templates_dir))
        templates.append(rel)
    return templates


def _iter_template_files(templates_dir: Path) -> list[Path]:
    """Return all .template.md files in the templates directory."""
    return sorted(templates_dir.rglob("*.template.md"))


def detect_user_customizations(
    agents_dir: Path,
    *,
    build_log: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Detect generated agent files that have been edited since last build.

    Compares the SHA-256 hash of each on-disk file against the hash recorded
    in ``build-log.json`` at the time of last generation.  A hash mismatch
    indicates the file has been modified since generation -- either by the user
    or by an automated agent (e.g. ``@agent-updater``).

    This result is **advisory**.  It surfaces for human review before the user
    commits to ``--merge`` or ``--overwrite``; it is not a hard block.

    Args:
        agents_dir: Path to the ``.github/agents/`` directory.
        build_log:  Pre-loaded build-log dict.  If ``None``, loaded from
                    ``agents_dir``.

    Returns:
        List of dicts, each with keys ``path`` (absolute path string) and
        ``reason`` (always ``"modified since last build"``).  Empty list if
        no customizations are detected or if ``build-log.json`` is absent.
    """
    try:
        if build_log is None:
            build_log = load_build_log(agents_dir)
    except (FileNotFoundError, ValueError):
        return []

    file_hashes: dict[str, str] = build_log.get("file_hashes", {})
    if not file_hashes:
        return []

    customized: list[dict[str, str]] = []
    for rel_path, recorded_hash in file_hashes.items():
        # rel_path may start with '../' (e.g. '../copilot-instructions.md')
        abs_path = (agents_dir / Path(rel_path)).resolve()
        if not abs_path.exists():
            continue
        current_hash = hashlib.sha256(abs_path.read_bytes()).hexdigest()[:16]
        if current_hash != recorded_hash:
            customized.append({
                "path": str(abs_path),
                "rel_path": rel_path,
                "reason": "modified since last build",
            })

    return customized


def _is_ignored_gate_pin(recorded: Path) -> bool:
    """True when *recorded* is the gate's interpreter pin and the ``.gitignore`` beside it ignores it.

    The pin is a machine path (Rule S-8), so a clean checkout never has it. Only the pin qualifies, and only
    when its ignore file is present and lists it: without that file a missing pin is still MISSING.
    *recorded* is the build-log path **unresolved**, and a symlink never qualifies: otherwise a tracked file
    (the gate itself) replaced by a dangling link named for the pin would resolve to it and read as LOCAL.
    """
    from agentteams.frameworks.claude import GATE_PIN_NAME  # lazy, like the emit import below

    if recorded.name != GATE_PIN_NAME or recorded.is_symlink():
        return False
    try:
        rules = (recorded.parent / ".gitignore").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return False
    return f"/{GATE_PIN_NAME}" in (line.strip() for line in rules)


def verify_output_integrity(
    agents_dir: Path,
    *,
    build_log: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Classify each build-recorded output file's current integrity (read-only).

    Compares every file in ``build-log.json``'s ``file_hashes`` against its
    current on-disk state and returns one entry per recorded file with keys
    ``rel_path``, ``path``, ``status`` and ``note``. ``status`` is one of:

    - ``OK``           — current 16-char SHA-256 matches the recorded hash.
    - ``MODIFIED``     — content changed since build (a legitimate USER-EDITABLE
      edit OR drift — undifferentiated, because a whole-file hash cannot say
      *where* the change is). Advisory, not a failure.
    - ``TRUNCATED``    — recorded file is now empty (size 0) though it was
      non-empty at build — a strong corruption tell.
    - ``MISSING``      — recorded file is absent (or unreadable).
    - ``LOCAL``        — the recorded file is the gate's machine-local interpreter pin, absent here and
      ignored by the ``.gitignore`` beside it (a clean checkout never has it). Advisory, not a failure;
      ``--check-wiring`` is the check for the pin.
    - ``FENCE-BROKEN`` — content changed AND the file's ``AGENTTEAMS`` fences no
      longer parse (unclosed/duplicate/mismatched) — a strong corruption tell.

    Returns an empty list when the build-log / ``file_hashes`` is absent; the
    caller treats that as ``UNKNOWN`` (cannot verify), not a failure.
    """
    try:
        if build_log is None:
            build_log = load_build_log(agents_dir)
    except (FileNotFoundError, ValueError):
        return []

    file_hashes: dict[str, str] = build_log.get("file_hashes", {})
    if not file_hashes:
        return []

    from agentteams import emit as _emit  # lazy import — avoid a drift<->emit cycle

    results: list[dict[str, str]] = []
    for rel_path, recorded_hash in file_hashes.items():
        abs_path = (agents_dir / Path(rel_path)).resolve()
        base = {"rel_path": rel_path, "path": str(abs_path)}
        if not abs_path.exists():
            if _is_ignored_gate_pin(agents_dir / Path(rel_path)):
                results.append({**base, "status": "LOCAL", "note": "machine-local gate interpreter pin, "
                                "gitignored by design and absent here; --check-wiring verifies it"})
                continue
            results.append({**base, "status": "MISSING", "note": "recorded file is absent"})
            continue
        try:
            data = abs_path.read_bytes()
        except OSError as exc:
            results.append({**base, "status": "MISSING", "note": f"unreadable: {exc}"})
            continue
        if len(data) == 0:
            results.append({**base, "status": "TRUNCATED", "note": "file is empty (was non-empty at build)"})
            continue
        if hashlib.sha256(data).hexdigest()[:16] == recorded_hash:
            results.append({**base, "status": "OK", "note": ""})
            continue
        fences = _emit._extract_fenced_regions(data.decode("utf-8", errors="replace"))
        if isinstance(fences, str):
            results.append({**base, "status": "FENCE-BROKEN", "note": f"fence parse error: {fences}"})
        else:
            results.append({**base, "status": "MODIFIED", "note": "content changed since build (edit or drift)"})

    return results
