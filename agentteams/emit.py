"""
emit.py — Write rendered agent files to disk.

Takes the list of (output_path, content) pairs from render.py
and writes them to the target output directory.

Safety features:
  - Dry-run mode: show what would be written without writing
  - No silent overwrite: existing files require --overwrite or --merge
  - Merge mode: section-fenced files preserve user-authored content
  - Summary report on completion
"""

from __future__ import annotations

import hashlib
import re
import warnings
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Atomic primitives extracted to agentteams/atomicio.py (CH-07); imported here
# for emit_all + re-exported so emit._atomic_write_text / emit._resolve_path stay stable.
from agentteams.atomicio import (  # noqa: F401 — re-exported for callers/tests
    _atomic_copy,
    _atomic_write_text,
    _resolve_path,
    _target_mode,
)
from agentteams.user_regions import merge_carry as _merge_carry, overwrite_carry as _overwrite_carry
from agentteams.project_text_carry import carry_project_text
from agentteams._retrieval_carry import carry_retrieval_edits

from agentteams.fences import (  # noqa: E402,F401  (carved for CH-07; re-exported)
    _merge_front_matter,
    _render_front_matter,
    _restore_blanked_front_matter_blocks,
    MergeResult,
    _BRIDGE_FENCE_BEGIN_RE,
    _FENCE_BEGIN_RE,
    _FENCE_END_RE,
    _LIVE_DATA_FENCES,
    _MACHINE_MANAGED_MERGE_OVERWRITE_PATHS,
    _SHRINK_NOTICE_SID_RE,
    _YAML_FM_RE,
    _detect_fence_shrink,
    _extract_fenced_regions,
    _fence_body,
    _is_machine_managed_merge_overwrite_path,
    _kept_fenced_sections,
    _merge_fenced_content,
    _release_reason,
    _shrink_notice_lines,
    _shrink_notice_sid,
    _write_lost_fence_sidecars,
)
from agentteams.project_notes import _ensure_project_notes_section, _is_agent_doc  # noqa: E402,F401  (CH-07 carve)
# Backup subsystem extracted to agentteams/backup.py (CH-07); re-exported so
# cli/, build_team, drift, and tests resolve emit.<symbol> unchanged.
from agentteams.frameworks.structural_merge import post_merge_structural
from agentteams._hardening_merge import preserve_unfenced_hardening
from agentteams.frameworks.codex import write_checked
from agentteams.learned_blocks import carry_learned_block
from agentteams._emit_build_state import _unmodified_since_build  # noqa: F401  (tests use emit.*)
from agentteams.fence_baseline import (
    block_digests as _fence_digests,
    for_run as _fence_baseline_for_run,
    load_for as _load_fence_baseline,
)
from agentteams.fence_twins import persist_dropped as _persist_twins
from agentteams.stale_surface_paths import notice as _stale_surface_notice, own_surface as _own_surface_of
from agentteams.front_matter_baseline import (
    keep_disk_front_matter, load_for as _front_matter_baseline, restore_dropped_handoffs)
from agentteams.front_matter_merge import _front_matter_keys
from agentteams.backup import (  # noqa: F401 — re-exported for callers/tests
    BACKUP_MANIFEST_NAME,
    BACKUP_MANIFEST_SCHEMA_VERSION,
    BackupResult,
    DEFAULT_BACKUP_KEEP_LAST,
    PruneResult,
    backup_output_dir, inert_backup_name,
    list_backups,
    prune_backups, prune_report,
    restore_backup,
    verify_backup,
    _backup_rel,
    _mirror_backup,
    _parse_backup_timestamp,
    _restore_dest,
    _write_backup_manifest,
)


# ---------------------------------------------------------------------------
# Result tracking
# ---------------------------------------------------------------------------

@dataclass
class DryRunEntry:
    """One per-file row in the dry-run preview (Plan 1).

    ``action`` is one of: WRITE, OVERWRITE, MERGE, MERGE-OVERWRITE-FENCED,
    UNCHANGED, SKIP. ``fence_actions`` is a list of {fence_id, action,
    delta_bytes} dicts populated for MERGE/MERGE-OVERWRITE-FENCED rows;
    Plan 3 (shrink-notice) consumes the same per-fence info.
    """
    path: str
    action: str
    fence_actions: list[dict[str, Any]] = field(default_factory=list)
    delta_bytes: int = 0


@dataclass
class DryRunReport:
    """Structured preview of what an ``--update`` / generate would write.

    Reporter is an explicit *extension point* — Plan 3 appends shrink notices
    into ``notices`` without forking the dry-run logic. Set by ``emit_all``
    when ``dry_run=True``; ``None`` on real runs.
    """
    entries: list[DryRunEntry] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)
    #: ``--update --merge --adopt-orphans`` plan (``cli.adopt_merge_gate``): the orchestrator, the
    #: exact slugs its ``agents:`` list would gain, and the clearance status. ``None`` otherwise.
    adopt_orphans_merge: dict[str, Any] | None = None
    at_risk_routed_agents: list[dict[str, Any]] = field(default_factory=list)  # cli.routing_at_risk (#392 item 12)
    routing_loss: dict[str, Any] | None = None  # RoutingLoss.as_report(): would_refuse + clear_with (#392 item 12)
    archetype_selection_reasons: dict[str, str] = field(default_factory=dict)  # #392 item 8
    selection_warnings: list[str] = field(default_factory=list)  # #392 item 8


@dataclass
class EmitResult:
    written: list[str] = field(default_factory=list)
    merged: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    dry_run: bool = False
    dry_run_report: DryRunReport | None = None
    # Plan 3: notices surfaced from any run (real or dry); aggregated and
    # printed once by build_team at end of run.
    notices: list[str] = field(default_factory=list)
    # legacy-skip visibility: subset of `skipped` containing files that were
    # skipped because they had no fence markers (unfenced legacy files).
    # Template updates targeting these files were NOT applied. Parallel list
    # `skipped_legacy_drift` flags whether the rendered content actually differs
    # from on-disk (True = template change was lost; False = harmless skip).
    skipped_legacy: list[str] = field(default_factory=list)
    skipped_legacy_drift: list[bool] = field(default_factory=list)
    # Auto-fence-on-update: legacy files that were (or, in dry-run, would be)
    # retrofitted with a `content` fence so their template region became
    # mergeable this run instead of being skipped.
    fence_injected: list[str] = field(default_factory=list)
    # T2.D5: paths whose merge was skipped because shrink_policy="halt"
    # detected a destructive shrink. Distinct from `skipped` (overwrite
    # declined) and `errors` (true failures) — these are intentional
    # non-writes that the operator can review.
    shrink_blocked: list[str] = field(default_factory=list)
    # "file: section" for each fence body the shrink guard kept, and each section the template no
    # longer has that was left in place: decisions the update report must be able to record.
    sections_preserved: list[str] = field(default_factory=list)
    sections_orphaned: list[str] = field(default_factory=list)
    # Each file's front matter in this run's template render: the baseline records what agentteams authored.
    template_front_matter: dict[str, dict[str, str]] = field(default_factory=dict)
    template_fence_digests: dict[str, dict[str, str]] = field(default_factory=dict)  # same, per fence (fence_baseline)

    @property
    def success(self) -> bool:
        return len(self.errors) == 0


def _normalize_generated_content(rel_path: str, content: str) -> str:
    """Return emitted content normalized for merge-safe markdown generation.

    Markdown outputs participate in section-fencing merge mode. When a rendered
    markdown file has no AGENTTEAMS fences at all, wrap the full file in a
    default fence block so future ``--merge`` runs can update it safely.

    Args:
        rel_path: Relative output path for the generated file.
        content: Rendered file body.

    Returns:
        Content ready for write/merge.
    """
    if not rel_path.endswith(".md"):
        return content

    existing_regions = _extract_fenced_regions(content)
    if isinstance(existing_regions, dict) and existing_regions:
        return content
    if isinstance(existing_regions, str):
        # A str is an ERROR message, not an absence of fences. Wrapping a file whose
        # fences are already malformed compounds the fault AND renames it: the wrap puts
        # the file's own markers inside `content`, so the operator is later shown
        # "Nested fence not allowed" about a template containing no nesting. That is
        # exactly how the conflict-auditor render truncation was misdiagnosed twice.
        #
        # Warn rather than raise: this runs inside a git pre-commit hook
        # (git_hooks.py:186, :240), and raising there would block a commit on a condition
        # the operator cannot fix from that context. Passing the content through unchanged
        # lets the merge reject it with the ACCURATE error.
        warnings.warn(
            f"{rel_path}: fences do not parse ({existing_regions}); leaving content "
            "unwrapped so the real error survives to the merge",
            stacklevel=2,
        )
        return content

    # If content has YAML front matter, wrap only the body so the front matter
    # stays at the top of the file (as required by all framework parsers).
    fm_match = _YAML_FM_RE.match(content)
    if fm_match:
        front_matter = fm_match.group(1)
        body = content[len(front_matter):]
        normalized = front_matter + "<!-- AGENTTEAMS:BEGIN content v=1 -->\n" + body
        if not normalized.endswith("\n"):
            normalized += "\n"
        normalized += "<!-- AGENTTEAMS:END content -->\n"
        return normalized

    normalized = "<!-- AGENTTEAMS:BEGIN content v=1 -->\n" + content
    if not normalized.endswith("\n"):
        normalized += "\n"
    normalized += "<!-- AGENTTEAMS:END content -->\n"
    return normalized


def emit_all(
    rendered_files: list[tuple[str, str]],
    *,
    output_dir: Path,
    dry_run: bool = False,
    overwrite: bool = False,
    merge: bool = False,
    yes: bool = False,
    shrink_policy: str = "preserve",
    backup_path: Path | None = None,
    auto_fence_legacy: bool = False,
    brief_derived_files: frozenset[str] = frozenset(),
    shrink_allow: frozenset[str] | None = None,
    discard_user_regions: bool = False,
    twin_sources: dict[str, Any] | None = None,
    twin_drop: bool | None = None,
) -> EmitResult:
    """Write rendered files to output_dir.

    Args:
        rendered_files: List of (relative_output_path, content) from render_all().
        output_dir:     Absolute path to the agents output directory.
        dry_run:        If True, print actions without writing any files.
        overwrite:      If True, overwrite existing files unconditionally.
                        Mutually exclusive with *merge*.
        merge:          If True, merge template-fenced regions into existing files
                        while preserving all user-authored content outside fences.
                        Mutually exclusive with *overwrite*.
        yes:            If True, answer 'yes' to all interactive prompts.
        shrink_policy:  Policy for fenced-region shrinks during merge.
                        "preserve" (default): keep the existing enriched body
                                for any fence the new render would shrink; still
                                apply template updates to non-shrinking fences.
                                Respectful, non-destructive — no content lost,
                                no whole-file block.
                        "warn": log notice, write smaller content (recoverable
                                via .lost.<sid>.md.agentteams-bak sidecar).
                        "halt": log notice, hold back each shrinking/unreleased fence
                                (non-halting fences still update), append to
                                result.shrink_blocked.
                        "allow": suppress notice, write smaller content.
                        Plan: references/plans/T2-D5-shrink-policy-2026-05-25.plan.md
        backup_path:    If provided, write per-fence ``.lost.<sid>.md.agentteams-bak`` sidecars
                        inside this directory whenever a merge fires a shrink
                        notice — capturing the full pre-merge fence body so the
                        operator can recover dropped hand-edits even under the
                        default ``warn`` policy. (W22 data-loss recovery.)
        brief_derived_files: Basenames whose fences the brief owns for this run
                        (never preserved on shrink); empty unless the brief
                        declares them. See ``fences._BRIEF_DERIVED_FILES``.
        shrink_allow:   Reviewed ``<rel path>:<fence id>@<digest>`` shrink overrides, already
                        resolved by the caller (``shrink_allow.resolve``: flags + env); None or
                        empty means none. Refused without a backup dir.
        twin_sources:   rel path -> ``fence_twins.TwinSource``; lets a merge prove an unfenced pre-fencing
                        twin is template text and drop it (only with a backup dir; see fence_twins).
        twin_drop:      Whether the run may drop twins; None means "when backup_path is set". A dry run
                        passes the real run's answer (``not --no-backup``) so its preview matches.

    Returns:
        EmitResult with results of all write operations.

    Raises:
        ValueError: If both *overwrite* and *merge* are True.
    """
    from agentteams import shrink_allow as _sa

    _allow = _sa.announce(shrink_allow or frozenset(), has_backup=backup_path is not None,
                          dry_run=dry_run)
    _allow_used: set[str] = set()
    _pinned = _sa.Report()
    if overwrite and merge:
        raise ValueError("overwrite and merge are mutually exclusive")

    result = EmitResult(
        dry_run=dry_run,
        dry_run_report=DryRunReport() if dry_run else None,
    )
    from agentteams.budget import authorization_fence_errors

    # Hard error, before any write: an authorization fence Antigravity would cut off, unless the deployed file
    # already has it there (total size only warns).
    result.errors.extend(authorization_fence_errors(rendered_files, output_dir))
    if result.errors:
        return result

    # Check for existing files before writing anything (only relevant for
    # overwrite path — merge handles its own existence check per-file)
    if not merge:
        existing: list[Path] = []
        for rel_path, _ in rendered_files:
            target = _resolve_path(output_dir, rel_path)
            if target.exists():
                existing.append(target)

        if existing and not overwrite and not dry_run:
            if not yes:
                print(f"\n{len(existing)} file(s) already exist:")
                for p in existing[:10]:
                    print(f"  {p}")
                if len(existing) > 10:
                    print(f"  ... and {len(existing) - 10} more")
                if sys.stdin.isatty():
                    try:
                        answer = input("\nOverwrite existing files? [y/N] ").strip().lower()
                    except EOFError:
                        answer = "n"
                else:
                    answer = "n"
                if answer != "y":
                    result.errors.append("Aborted: user declined to overwrite existing files")
                    return result
            overwrite = True

    # Provenance for unfenced-drift reporting: which recorded outputs still match the hash
    # written at last generation, i.e. which files nobody has edited since. Reuses
    # `drift.detect_user_customizations` rather than re-deriving the comparison — it already
    # owns the hash algorithm the build log was written with. Computed once per run, not per
    # file. Any failure yields an empty set, which means "assume modified" and report nothing:
    # the conservative direction, since a false "unmodified" would blame the operator's own
    # prose on the template.
    _unmodified = _unmodified_since_build(output_dir)
    _fm_baseline = _front_matter_baseline(output_dir)
    _fence_bl = _fence_baseline_for_run(output_dir, merge=merge, dry_run=dry_run, twin_drop=twin_drop, backup_path=backup_path)
    # Retrieval carry uses the on-disk baseline for `is_unedited` even under `--no-backup`
    # (when `_fence_bl` is `{}` so shrink-release stays disabled).
    _retrieval_bl = _fence_bl if _fence_bl else (_load_fence_baseline(output_dir) if merge and not dry_run else {})
    _own_surface = _own_surface_of(output_dir) if merge else None  # F10: stale cross-surface path notice

    # Write files
    for rel_path, content in rendered_files:
        target = _resolve_path(output_dir, rel_path)
        normalized_content = _normalize_generated_content(rel_path, content)
        result.template_front_matter[rel_path] = _front_matter_keys(normalized_content)
        result.template_fence_digests[rel_path] = _fence_digests(normalized_content)
        normalized_content = _ensure_project_notes_section(rel_path, normalized_content)
        normalized_content, _lb_n = carry_learned_block(rel_path, normalized_content, target)  # every path
        result.notices.extend(f"{rel_path}: {n}" for n in _lb_n)

        # Auto-fence-on-update: retrofit a `content` fence onto an eligible
        # legacy (unfenced) file so its template region becomes mergeable this
        # run instead of being skipped. Default-on at the CLI (build_team passes
        # auto_fence_legacy=True unless --no-add-fence-markers); --yes-gated;
        # never applied to machine-managed overwrite-fenced paths. Content-safe:
        # the pre-injection backup retains the original legacy body (recoverable),
        # and the shrink-guard below still suppresses material template shrinks.
        auto_fenced_now = False
        _auto_wrapped: str | None = None
        if (
            merge
            and auto_fence_legacy
            and yes
            and target.exists()
            and not _is_machine_managed_merge_overwrite_path(rel_path, normalized_content)
        ):
            try:
                _pre_text = target.read_text(encoding="utf-8")
            except OSError:
                _pre_text = None
            # A TOML retrofit needs a backup dir (security A4 condition 1); Markdown never did.
            if _pre_text is not None and (backup_path is not None or dry_run
                                          or not rel_path.endswith(".toml")):
                from agentteams.fence_inject import legacy_retrofit
                _auto_wrapped = legacy_retrofit(rel_path, _pre_text)
                auto_fenced_now = _auto_wrapped is not None
            if auto_fenced_now and _auto_wrapped is not None:
                if dry_run:
                    result.fence_injected.append(f"{target} (dry-run)")
                else:
                    if backup_path is not None:
                        backup_path.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(target, backup_path / inert_backup_name(target.name))
                    _atomic_write_text(target, _auto_wrapped)
                    result.fence_injected.append(str(target))

        if dry_run:
            # Plan 1: compute the action accurately (mirror the real write
            # path's classification) and record a structured DryRunEntry.
            # Per-file action precedence matches the write branches below.
            entry = DryRunEntry(path=str(target), action="WRITE")
            existing_text: str | None = None
            try:
                if target.exists():
                    existing_text = target.read_text(encoding="utf-8")
            except OSError:
                existing_text = None
            # Dry-run fidelity: if the real run would auto-fence this legacy file,
            # merge against the (in-memory) wrapped body so the reported action
            # matches the live run instead of showing a legacy SKIP.
            if auto_fenced_now and _auto_wrapped is not None:
                existing_text = _auto_wrapped

            if (merge and existing_text is not None
                    and _is_machine_managed_merge_overwrite_path(rel_path, normalized_content, existing_text)):
                # Mirror the real path: machine-managed maps full-replace in merge, carrying user regions (#533).
                normalized_content = _merge_carry(rel_path, existing_text, normalized_content,
                                                  result.dry_run_report.notices, discard=discard_user_regions, dry_run=True)
                normalized_content, _hardening_notices = preserve_unfenced_hardening(
                    rel_path, existing_text, normalized_content
                )
                result.dry_run_report.notices.extend(_hardening_notices)
                if existing_text == normalized_content:
                    entry.action = "UNCHANGED"
                else:
                    entry.action = "MERGE-OVERWRITE-FENCED"
                    entry.delta_bytes = len(normalized_content) - len(existing_text)
            elif merge and existing_text is not None:
                _stale = _stale_surface_notice(rel_path, existing_text, normalized_content, _own_surface)
                if _stale:
                    result.notices.append(_stale)
                mr = _merge_fenced_content(
                    normalized_content,
                    existing_text,
                    preserve_on_shrink=(shrink_policy == "preserve"),
                    additive_on_shrink=(shrink_policy == "additive"),
                    halt_on_shrink=(shrink_policy == "halt"),
                    rel_path=rel_path,
                    brief_derived_files=brief_derived_files,
                    shrink_allow=_allow,
                    twin_source=(twin_sources or {}).get(rel_path), twin_drop=bool(twin_drop),
                    fence_baseline=_fence_bl.get(rel_path))
                _sa.track(_allow_used, _pinned, rel_path, existing_text, mr)
                # Plan 3: dry-run preview also surfaces the notices that the
                # real run would emit (D-4 from update-dry-run plan).
                # Annotate so operators understand what the real run will do
                # with each shrink — preserve in place, or sidecar+write.
                for notice in mr.shrink_notices:
                    sid = _shrink_notice_sid(notice)
                    is_shrink_or_mig = (
                        "body shrank" in notice
                        or "list item(s)" in notice
                        or "lost concrete refs" in notice
                        or sid in mr.lost_fence_bodies
                        or sid in mr.shrink_halted
                        or sid in mr.shrink_pinned
                    )
                    if not is_shrink_or_mig:
                        suffix = ""
                    elif shrink_policy == "preserve" and sid in mr.lost_fence_bodies:
                        why = _release_reason(mr, sid)
                        suffix = f" ({why}: the real run will replace it and keep the prior body in a .lost.<sid>.md.agentteams-bak sidecar in the backup dir)"
                    elif shrink_policy == "preserve":
                        suffix = " (existing enriched body will be retained; template update suppressed for this fence — use --shrink-policy=allow to force)"
                    elif shrink_policy == "halt" and sid in mr.shrink_halted:
                        suffix = (" (the real run will hold back this fence: its current body is kept, "
                                  "no .lost sidecar is written for it, and the run exits 1)")
                    elif shrink_policy == "additive":
                        # Additive notices are self-describing (either "spliced in N
                        # sub-section(s)" or a fall-back-to-preserve message); no generic
                        # sidecar/allow suffix applies.
                        suffix = ""
                    else:
                        suffix = " (prior body will be preserved in a .lost.<sid>.md.agentteams-bak sidecar in the backup dir on the real run)"
                    annotated = f"{rel_path}: {notice}{suffix}"
                    result.notices.append(annotated)
                    if result.dry_run_report is not None:
                        result.dry_run_report.notices.append(annotated)
                # Partial fence adoption collides silently, so the dry run is exactly where it
                # needs to be visible: after the real run the operator is reading a file that
                # already has two copies. Same notices the real path emits.
                for notice in mr.duplicate_section_notices:
                    annotated = f"{rel_path}: {notice}"
                    result.notices.append(annotated)
                    if result.dry_run_report is not None:
                        result.dry_run_report.notices.append(annotated)
                # T5.1 / IV.1: in dry-run, also pre-flight the halt decision
                # so operators see what a real --shrink-policy=halt run would
                # block, without actually modifying any file.
                if (
                    mr.shrink_halted
                    and shrink_policy == "halt"
                    and result.dry_run_report is not None
                ):
                    result.shrink_blocked.append(str(target))
                if mr.has_errors:
                    legacy_no_fence = all(
                        "No fence markers detected" in e for e in mr.parse_errors
                    )
                    if legacy_no_fence and _is_machine_managed_merge_overwrite_path(rel_path, normalized_content):
                        if existing_text == normalized_content:
                            entry.action = "UNCHANGED"
                        else:
                            entry.action = "MERGE-OVERWRITE-FENCED"
                            entry.delta_bytes = len(normalized_content) - len(existing_text)
                    else:
                        entry.action = "SKIP"
                        if legacy_no_fence:
                            result.skipped_legacy.append(str(target))
                            result.skipped_legacy_drift.append(
                                existing_text != normalized_content
                            )
                elif mr.shrink_halted and mr.merged_content == existing_text:
                    # Full halt (all fences or whole-body migration halted): skip tail transforms,
                    # but still surface read-only merge advisories before returning UNCHANGED.
                    _emit_merge_advisories(result, rel_path, mr, fm_applied=False, include_dups=False)
                    entry.action = "UNCHANGED"
                else:
                    # Run the SAME front-matter merge the real path runs. Without this the
                    # preview compares content whose front matter was never merged, so a file
                    # whose only change is a front-matter key compares equal and is reported
                    # UNCHANGED — which is what hid a widened `allowed-tools` grant on
                    # 2026-08-03. Front matter is where capability grants live, and --dry-run is
                    # what an operator reads before approving one. `_merge_front_matter` is pure:
                    # it returns keys and notices and writes nothing, so the preview stays a
                    # preview.
                    if mr.migrated:   # the whole-body migration took the render's front matter
                        mr.merged_content = keep_disk_front_matter(mr.merged_content, existing_text)
                    _pv_keys, _pv_applied, _pv_props = _merge_front_matter(
                        normalized_content, mr.merged_content, _fm_baseline.get(rel_path)
                    )
                    _pv_content = (
                        _render_front_matter(mr.merged_content, _pv_keys)
                        if _pv_applied
                        else mr.merged_content
                    )
                    _pv_content, _pv_sn = post_merge_structural(rel_path, normalized_content, _pv_content)
                    result.notices.extend(f"{rel_path}: {n}" for n in _pv_sn)  # pure: dry-run fidelity
                    # ...and SURFACE what that merge decided. Classifying the file as MERGE
                    # instead of UNCHANGED (below) tells an operator that *something* changed;
                    # it does not tell them a capability grant widened. The real run emits
                    # "front matter: 'allowed-tools' updated to ... (unmodified since
                    # generation)"; before this, --dry-run computed those exact notices and
                    # threw them away.
                    #
                    # That gap is the reason this matters more than an ordinary preview
                    # improvement: C-3 makes a capability change privileged, --dry-run is what
                    # an operator reads before authorising one, and the preview was silent
                    # about precisely the change that most needs review. It was found only
                    # because a merge was rehearsed against an isolated copy of a real tree
                    # rather than trusted from its dry run (2026-08-03).
                    #
                    # Both streams, matching the real path: `_pv_applied` is what the merge
                    # WILL do, `_pv_props` is what it proposes but cannot do on its own
                    # authority (an escalation it will report rather than apply).
                    _pv_content, _pv_hand = restore_dropped_handoffs(
                        _pv_content, existing_text, _fm_baseline.get(rel_path))
                    for notice in list(_pv_applied) + list(_pv_props) + _pv_hand:
                        annotated = f"{rel_path}: {notice}"
                        result.notices.append(annotated)
                        if result.dry_run_report is not None:
                            result.dry_run_report.notices.append(annotated)
                    # Drift on front matter the merge did NOT apply, plus deleted-constraint notices.
                    _emit_merge_advisories(result, rel_path, mr, fm_applied=bool(_pv_applied), include_dups=False)
                    migrated = _ensure_project_notes_section(rel_path, _pv_content)
                    if (
                        not mr.content_changed
                        and not mr.sections_added
                        and not _pv_applied
                        and migrated == existing_text
                    ):
                        entry.action = "UNCHANGED"
                    else:
                        entry.action = "MERGE"
                        entry.delta_bytes = len(migrated) - len(existing_text)
                        for sid in mr.sections_replaced:
                            entry.fence_actions.append({"fence_id": sid, "action": "replaced"})
                        for sid in mr.sections_added:
                            entry.fence_actions.append({"fence_id": sid, "action": "added"})
                        for sid in mr.sections_orphaned:
                            entry.fence_actions.append({"fence_id": sid, "action": "orphaned"})
                        for sid in mr.sections_preserved:
                            entry.fence_actions.append({"fence_id": sid, "action": "preserved"})
                        for sid in mr.shrink_halted:
                            entry.fence_actions.append({"fence_id": sid, "action": "halted"})
            elif existing_text is not None and not overwrite:
                entry.action = "SKIP"
            elif existing_text is not None and overwrite:
                if not discard_user_regions:
                    normalized_content, _ = _overwrite_carry(rel_path, existing_text, normalized_content,
                                                             notices=result.dry_run_report.notices, dry_run=True)
                if existing_text == normalized_content:
                    entry.action = "UNCHANGED"
                else:
                    entry.action = "OVERWRITE"
                    entry.delta_bytes = len(normalized_content) - len(existing_text)
            else:
                entry.action = "WRITE"
                entry.delta_bytes = len(normalized_content)

            assert result.dry_run_report is not None  # set above
            result.dry_run_report.entries.append(entry)
            # Back-compat: keep the human-readable per-file line + the
            # `written` count current callers expect.
            print(f"[DRY RUN] {entry.action} {target}")
            result.written.append(str(target))
            continue

        # Merge path
        if merge and target.exists():
            existing_text = target.read_text(encoding="utf-8")
            # Machine-managed maps (graph/architecture .md and .svg) carry no
            # user-editable region — full-replace them in merge mode instead of
            # fence-merging. The unfenced SVGs already reach a full-replace via the
            # legacy-no-fence branch below, but the .md variants ARE fenced, so
            # _merge_fenced_content would keep the stale body and the roster table
            # would drift behind its companion diagram when the team grows.
            if _is_machine_managed_merge_overwrite_path(rel_path, normalized_content, existing_text):
                normalized_content = _merge_carry(rel_path, existing_text, normalized_content, result.errors,
                                                  discard=discard_user_regions)
                normalized_content, _hardening_notices = preserve_unfenced_hardening(
                    rel_path, existing_text, normalized_content
                )
                result.notices.extend(_hardening_notices)
                if existing_text == normalized_content:
                    result.unchanged.append(str(target))
                else:
                    try:
                        _atomic_write_text(target, normalized_content)
                        result.merged.append(str(target))
                    except OSError as exc:
                        result.errors.append(f"Failed to write {target}: {exc}")
                continue
            if _kept_fenced_sections(rel_path, normalized_content, existing_text):
                result.notices.append(
                    f"{rel_path}: the template render has no AGENTTEAMS fence, so the on-disk fenced sections are "
                    "kept as they are (a full replace would discard them); re-render it with --overwrite after "
                    "review to adopt the template")
            _stale = _stale_surface_notice(rel_path, existing_text, normalized_content, _own_surface)
            if _stale:
                result.notices.append(_stale)
            merge_result = _merge_fenced_content(
                normalized_content,
                existing_text,
                preserve_on_shrink=(shrink_policy == "preserve"),
                additive_on_shrink=(shrink_policy == "additive"),
                halt_on_shrink=(shrink_policy == "halt"),
                file_is_unmodified=(rel_path in _unmodified),
                rel_path=rel_path,
                brief_derived_files=brief_derived_files,
                shrink_allow=_allow,
                twin_source=(twin_sources or {}).get(rel_path), twin_drop=twin_drop is not False and backup_path is not None,
                fence_baseline=_fence_bl.get(rel_path))
            _sa.track(_allow_used, _pinned, rel_path, existing_text, merge_result)
            # Full halt (all fences or whole-body migration held back): skip non-fence tail transforms
            # and do not write, while still surfacing notices and recording shrink_blocked (Security Cond 1).
            if merge_result.shrink_halted and merge_result.merged_content == existing_text:
                _emit_merge_advisories(result, rel_path, merge_result, fm_applied=False, include_dups=True)
                result.notices.extend(
                    _shrink_notice_lines(rel_path, merge_result, shrink_policy, backup_path, halted=True)
                )
                result.shrink_blocked.append(str(target))
                _emit_halt_stderr(rel_path, existing_text, merge_result.shrink_halted, partial=False)
                continue
            _moved, _bad = carry_project_text(rel_path, existing_text, merge_result, _fence_bl.get(rel_path), backup_path)
            result.notices += [f"{rel_path}: {n}" for n in _moved]
            result.errors += [f"{rel_path}: {e}" for e in _bad]
            _ret_moved, _ret_bad = carry_retrieval_edits(
                rel_path, existing_text, merge_result, _retrieval_bl.get(rel_path), backup_path,
                output_dir=output_dir,
            )
            result.notices += [f"{rel_path}: {n}" for n in _ret_moved]
            result.errors += [f"{rel_path}: {e}" for e in _ret_bad]
            # Front-matter drift: the template's front matter moved on while this file kept its own; merge
            # cannot fix it (front matter is outside every fence), so say so. Without this, a template `tools:`
            # change reaches new teams only, and no run output mentions it (verified 2026-07-30
            # against two downstream repos).
            # Three-way front-matter merge. Front matter cannot be fenced (YAML must be the
            # first bytes of the file), so it needs its own mechanism. Metadata keys whose
            # baseline proves the project never edited them are applied; capability keys and
            # genuine conflicts are reported instead — see fences._merge_front_matter.
            if merge_result.migrated:   # the whole-body migration took the render's front matter (portal)
                merge_result.merged_content = keep_disk_front_matter(merge_result.merged_content, existing_text)
            _merged_keys, _fm_applied, _fm_proposals = _merge_front_matter(
                normalized_content,
                merge_result.merged_content,
                _fm_baseline.get(rel_path),
            )
            if _fm_applied:
                merge_result.merged_content = _render_front_matter(
                    merge_result.merged_content, _merged_keys
                )
            for notice in _fm_applied:
                result.notices.append(f"{rel_path}: {notice}")
            for notice in _fm_proposals:
                result.notices.append(f"{rel_path}: {notice}")
            for notice in merge_result.front_matter_drift:
                if "front matter:" in notice and _fm_applied:
                    continue          # already applied above; do not also report it as drift
                result.notices.append(
                    f"{rel_path}: {notice} — preserved on-disk value; edit the file directly if "
                    f"the template's version is wanted"
                )
            # Last line of defense against block-collapse (issue #131 recurrence, 2026-08-21):
            # never write a front matter that BLANKS a roster/list block populated on disk. The
            # empty value can arrive from a non-emit (fleet/sync/interop) path this merge never
            # sees, so the guard compares the about-to-be-written content against the real
            # on-disk file and restores any populated block that collapsed to empty.
            merge_result.merged_content, _fm_guard_notices = _restore_blanked_front_matter_blocks(
                merge_result.merged_content, existing_text
            )
            merge_result.merged_content, _fm_hand = restore_dropped_handoffs(  # portal, 2026-10-11
                merge_result.merged_content, existing_text, _fm_baseline.get(rel_path))
            for notice in _fm_guard_notices + _fm_hand:
                result.notices.append(f"{rel_path}: {notice}")
            # #15/#16: structurally-owned unfenced regions (goose sub_recipes; AGENTS.md rules).
            merge_result.merged_content, _sn = post_merge_structural(
                rel_path, normalized_content, merge_result.merged_content)
            result.notices.extend(f"{rel_path}: {n}" for n in _sn)
            # Partial fence adoption: a template fenced a section this team predates, so the
            # fenced block landed beside the deployed file's unfenced copy. Reported, never
            # auto-resolved — see fences._detect_duplicate_sections.
            for notice in merge_result.duplicate_section_notices:
                result.notices.append(f"{rel_path}: {notice}")
            result.notices.extend(_persist_twins(rel_path, merge_result.twins_dropped, backup_path))
            # A rule that vanished from an unfenced region is never restored by a merge, and
            # the drift notice above is silent on edited files — which is every tampered file.
            for notice in merge_result.deleted_constraint_notices:
                result.notices.append(f"{rel_path}: {notice}")
            # Plan 3: surface shrink Notices from this merge (real-run path).
            # T2.D5: shrink_policy controls whether to surface and whether
            # to write the smaller content.
            result.notices.extend(
                _shrink_notice_lines(
                    rel_path, merge_result, shrink_policy, backup_path,
                    halted=bool(merge_result.shrink_halted),
                )
            )
            if merge_result.shrink_halted:
                result.shrink_blocked.append(str(target))
                _emit_halt_stderr(rel_path, existing_text, merge_result.shrink_halted, partial=True)
            if merge_result.has_errors:
                legacy_no_fence = all(
                    "No fence markers detected" in err for err in merge_result.parse_errors
                )
                if legacy_no_fence and _is_machine_managed_merge_overwrite_path(rel_path, normalized_content):
                    if existing_text == normalized_content:
                        result.unchanged.append(str(target))
                    else:
                        try:
                            if write_checked(_atomic_write_text, target, rel_path, normalized_content, result.errors):
                                result.merged.append(str(target))
                        except OSError as exc:
                            result.errors.append(f"Failed to write {target}: {exc}")
                else:
                    for err in merge_result.parse_errors:
                        print(f"  ⚠  Merge skipped ({target.name}): {err}", file=sys.stderr)
                    result.skipped.append(str(target))
                    if legacy_no_fence:
                        result.skipped_legacy.append(str(target))
                        result.skipped_legacy_drift.append(
                            existing_text != normalized_content
                        )
            else:
                result.sections_preserved.extend(f"{rel_path}: {s}" for s in merge_result.sections_preserved)
                result.sections_orphaned.extend(f"{rel_path}: {s}" for s in merge_result.sections_orphaned)
                migrated = _ensure_project_notes_section(
                    rel_path, merge_result.merged_content
                )
                if (
                    not merge_result.shrink_halted
                    and not merge_result.content_changed
                    and not merge_result.sections_added
                    and migrated == existing_text
                ):
                    result.unchanged.append(str(target))
                elif (
                    merge_result.content_changed
                    or merge_result.sections_added
                    or migrated != existing_text
                ):
                    try:  # a TOML that won't parse is refused, and this run's retrofit undone (write_checked)
                        if _ok := write_checked(_atomic_write_text, target, rel_path, migrated, result.errors,
                                                restore=_pre_text if auto_fenced_now else None):
                            result.merged.append(str(target))
                        if _ok and merge_result.sections_orphaned:
                            print(
                                f"  ⚠  {target.name}: {len(merge_result.sections_orphaned)} "
                                f"orphaned section(s) left in place: "
                                f"{', '.join(merge_result.sections_orphaned)}",
                                file=sys.stderr,
                            )
                    except OSError as exc:
                        result.errors.append(f"Failed to write {target}: {exc}")
            continue

        if target.exists() and not overwrite:
            result.skipped.append(str(target))
            continue

        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            existing = target.read_text(encoding="utf-8") if target.exists() else None
            if existing is not None and not discard_user_regions:
                # P5a: --overwrite keeps the user-editable regions (Notes / Rules); see user_regions.
                normalized_content, problems = _overwrite_carry(rel_path, existing, normalized_content,
                                                                notices=result.notices, errors=result.errors)
                if problems:
                    continue
            if existing == normalized_content:
                result.unchanged.append(str(target))
            elif write_checked(_atomic_write_text, target, rel_path, normalized_content, result.errors):
                result.written.append(str(target))
        except OSError as exc:
            result.errors.append(f"Failed to write {target}: {exc}")

    _sa.warn_unused(_allow, _allow_used)
    _pinned.write()
    from agentteams.budget import warn_agents_md_budget

    warn_agents_md_budget(rendered_files, output_dir, dry_run=dry_run)  # D6b-1: advisory, never fails
    return result


# ---------------------------------------------------------------------------
# Summary report
# ---------------------------------------------------------------------------

# The run's printed reports live in emit_report (CH-07 carve); re-exported for existing callers.
from agentteams.emit_report import _dry_run_counts, print_dry_run_report, print_summary  # noqa: E402,F401


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def file_hash(path: Path) -> str:
    """Return the first 8 characters of the SHA-256 hash of a file."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest[:8]


def _emit_merge_advisories(
    result: EmitResult,
    rel_path: str,
    mr: MergeResult,
    *,
    fm_applied: bool,
    include_dups: bool,
) -> None:
    """Append front-matter drift, deleted-constraint, and optional duplicate-section notices."""
    advisories: list[str] = []
    for notice in mr.front_matter_drift:
        if "front matter:" in notice and fm_applied:
            continue
        advisories.append(
            f"{rel_path}: {notice} — preserved on-disk value; edit the file directly if "
            f"the template's version is wanted"
        )
    if include_dups:
        advisories.extend(f"{rel_path}: {n}" for n in mr.duplicate_section_notices)
    advisories.extend(f"{rel_path}: {n}" for n in mr.deleted_constraint_notices)
    result.notices.extend(advisories)
    if result.dry_run_report is not None:
        result.dry_run_report.notices.extend(advisories)


def _halt_allow_hints(rel_path: str, existing_text: str, sids: list[str]) -> str:
    """Return space-separated ``--shrink-allow <rel>:<sid>@<12-hex>`` CLI hints for halted fences."""
    from agentteams import shrink_allow as _sa

    regions = _extract_fenced_regions(existing_text)
    region_map = regions if isinstance(regions, dict) else {}
    hints: list[str] = []
    for sid in sids:
        block = region_map.get(sid, "")
        entry = _sa.key(rel_path, sid, block) if block else f"{rel_path}:{sid}"
        hints.append(f"--shrink-allow {entry}")
    return " ".join(hints)


def _emit_halt_stderr(rel_path: str, existing_text: str, sids: list[str], *, partial: bool) -> None:
    """Print the stderr shrink-halt advisory with content-bound ``--shrink-allow`` hints."""
    verb = (
        f"held back {len(sids)} fence(s) in {rel_path} (other fences updated)"
        if partial
        else f"refused to write {rel_path} ({len(sids)} shrink notice(s))"
    )
    hints = _halt_allow_hints(rel_path, existing_text, sids)
    print(
        f"  ⛔  shrink-halt: {verb}. "
        f"Read each section's old and new body, then release it with "
        f"{hints}, or re-run with --shrink-policy=warn or allow to override.",
        file=sys.stderr,
    )
