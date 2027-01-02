"""Fleet run report: ``report.json``, ``summary.md`` and the closing console summary.

Split out of ``agentteams.fleet`` to keep that module under the CH-07 line ceiling.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict
from pathlib import Path

from agentteams._fleet_shrink_grants import shrink_grant_summary
from agentteams._fleet_snapshot import LEGACY_SNAPSHOT_REVIEW_PREFIX, SNAPSHOT_REVIEW_PREFIX
from agentteams.user_regions import MERGE_REFUSED, MERGE_WOULD_REFUSE
from agentteams.vulnscan.project_policy import ENROLL_HINT

#: A ``build_team`` gate refusal line: ``[SEC-GATE/INTEL-FRESHNESS] blocked: …``, ``[UPDATE-LOCK] refused: …``.
_GATE_REFUSAL_RE = re.compile(r"\[[A-Z][A-Za-z0-9/:_-]*\] (blocked|refused):")
#: What ``user_regions.merge_carry`` writes when a merge refuses a file to keep its user region (#533).
REGION_REFUSAL_MARKERS = (f": {MERGE_REFUSED}: ", f": {MERGE_WOULD_REFUSE}: ")
#: Leads the row detail for such a refusal: the file no longer receives template updates until it is fixed by hand.
REGION_REFUSAL_LABEL = "USER REGION REFUSED (file not updated until fixed by hand): "


def region_refusal(out: str) -> str | None:
    """Return the first user-region refusal in a target's captured output, labelled for the report row.

    Args:
        out: The target run's captured stdout and stderr.

    Returns:
        The labelled refusal line (at most 160 characters), or None when the run refused nothing.

    Raises:
        Nothing.
    """
    for line in out.splitlines():
        if any(m in line for m in REGION_REFUSAL_MARKERS):
            return (REGION_REFUSAL_LABEL + line.strip().removeprefix("Notice: "))[:160]
    return None


def first_error(out: str) -> str:
    """Return the line a FAIL row's detail shows: a user-region refusal first, else the first error line.

    After a refusal, in order: the ``[fleet] exception:`` line, a gate refusal line (``[SEC-GATE/…] blocked:``,
    ``[UPDATE-LOCK] refused:``), ``Validation errors:``, then the first ``Error`` / ``Traceback`` line. A bare
    ``Errors:`` or ``Validation errors:`` header gives way to the line under it, so the detail names the file or
    field rather than the header.

    Args:
        out: The target run's captured stdout and stderr.

    Returns:
        At most 160 characters.

    Raises:
        Nothing.
    """
    refused = region_refusal(out)
    if refused:
        return refused
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    for match in (lambda ln: ln.startswith("[fleet] exception:"), _GATE_REFUSAL_RE.match,
                  lambda ln: ln == "Validation errors:", lambda ln: ln.startswith("Error") or "Traceback" in ln):
        for i, line in enumerate(lines):
            if match(line):
                header = line in ("Errors:", "Validation errors:") and i + 1 < len(lines)
                return (lines[i + 1] if header else line)[:160]
    return "non-zero exit (see captured output)"


def write_report(results, report_root: Path, parent: Path, apply: bool, frameworks: str) -> int:
    """Write ``report.json`` and ``summary.md`` for a fleet run and print the closing summary.

    Args:
        results: The run's ``WorkspaceResult`` list.
        report_root: The run's report directory (created if missing).
        parent: The fleet parent directory.
        apply: Whether this was an apply run (else dry-run).
        frameworks: The ``--fleet-frameworks`` value.

    Returns:
        1 when any target FAILed (so CI can gate), else 0; REVIEW exits 0 with a notice.
    """
    rows = []
    counts: dict[str, int] = {}
    for wr in results:
        for tr in wr.targets:
            row = asdict(tr)
            notes = getattr(wr, "snapshot_notes", None) or []   # credential warnings / refusals from the snapshot
            if notes:
                row["detail"] = tr.detail = "; ".join([row["detail"], *notes] if row["detail"] else notes)
            if row["status"] not in ("FAIL", "SKIP") and any(
                n.startswith((SNAPSHOT_REVIEW_PREFIX, LEGACY_SNAPSHOT_REVIEW_PREFIX)) for n in notes
            ):
                row["status"] = tr.status = "REVIEW"   # recorded possible secret or legacy branch snapshot needs review
            rows.append(row)
            counts[tr.status] = counts.get(tr.status, 0) + 1

    # Projects whose brief states no vulnerability_scanning level: reported, never enrolled here.
    unanswered = [w.path for w in results if getattr(w, "vulnscan_unanswered", False)]
    report_root.mkdir(parents=True, exist_ok=True)
    payload = {
        "parent": str(parent),
        "frameworks": frameworks,
        "applied": apply,
        "summary": counts,
        "vulnscan_unanswered": len(unanswered),
        "workspaces": [asdict(w) for w in results],
    }
    (report_root / "report.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    lines = [f"# Fleet update report ({'apply' if apply else 'dry-run'})", "",
             f"- Parent: `{parent}`", f"- Frameworks: {frameworks}",
             f"- Status counts: {counts}",
             f"- Vulnerability scanning unanswered: {len(unanswered)}"
             + (f" (answer with `{ENROLL_HINT} --discover {parent}`)" if unanswered else ""), "",
             "| workspace | target | status | +/- | shrink | grant warnings | UE-del | detail |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(
            f"| {Path(r['workspace']).name} | {r['target']} | {r['status']} | "
            f"+{r['added_lines']}/-{r['removed_lines']} | {len(r['shrink_notices'])} | "
            f"{len(r['shrink_grant_warnings'])} | {len(r['user_editable_deletions'])} | {r['detail']} |"
        )
    (report_root / "summary.md").write_text("\n".join(lines + shrink_grant_summary(rows)) + "\n", encoding="utf-8")

    print("\n" + "=" * 70)
    print(f"Fleet {'apply' if apply else 'dry-run'} complete: {counts}")
    print(f"Report: {report_root}")
    if unanswered:
        print(f"  vulnerability scanning: {len(unanswered)} project(s) unanswered — answer with "
              f"`{ENROLL_HINT} --discover {parent}`")
    # IM item 13a: a brief that doesn't match its schema is warn-only; say so on the console, not only in report.json.
    if schema := [r for r in rows if r.get("schema_warnings")]:
        print(f"  project-description schema: {len(schema)} workspace(s) with a brief that doesn't match it "
              f"(warn only; see schema_warnings in report.json)")
    review = [r for r in rows if r["status"] in ("REVIEW", "FAIL")]
    if review:
        print(f"  ⚠  {len(review)} target(s) need review:")
        for r in review[:10]:
            print(f"     [{r['status']}] {Path(r['workspace']).name}/{r['target']} — {r['detail']}")
    # Non-zero exit only on a real FAIL (so CI can gate); REVIEW is exit 0 with notice.
    return 1 if counts.get("FAIL") else 0
