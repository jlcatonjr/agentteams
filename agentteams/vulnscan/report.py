"""Findings, reports, exit codes and day-over-day diffs.

Exit codes are shared by every subcommand:

| Code | Meaning |
|---|---|
| ``0`` | Nothing at or above the threshold |
| ``1`` | Findings at or above ``--fail-on`` |
| ``3`` | A feed failed, so part of the target is **unscanned** (never reported as clean) |
| ``4`` | A malicious package version or a compromise indicator is present |

A finding an operator-signed known entry covers (:mod:`.known`) stays in the report, graded ``known until
<date>``, and does not count toward ``1``; it can never cover ``3`` or ``4``.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import asdict, dataclass, field

from agentteams.vulnscan import REPORT_SCHEMA_VERSION
from agentteams.vulnscan.osv import SEVERITY_NAME, SEVERITY_RANK, UNSCORED_AS
from agentteams.vulnscan.versions import is_prerelease

EXIT_CLEAN, EXIT_FINDINGS, EXIT_UNSCANNED, EXIT_COMPROMISE = 0, 1, 3, 4
#: ``Finding.name`` of the OS release check (``kind="host"``, :mod:`.engine`); :mod:`.server_fixplan` gives it its
#: own plan line.
OS_RELEASE = "os-release"
#: Highest severity of a range finding where only part of the allowed range is affected (MODERATE).
PARTIAL_RANGE_CAP = SEVERITY_RANK["MODERATE"]
#: How the summary names a finding kind where it differs from the kind (``range``: an unpinned requirement
#: range, :mod:`.specifiers`; ``image``: a container base image, :mod:`.images`).
KIND_LABEL = {"range": "requirement range", "image": "base image", "action": "GitHub Action"}
#: Distro verdicts of an OS-managed package finding (:mod:`.distro_verdict`), best first.
DISTRO_VERDICTS = ("fixed-in-installed", "fix-available-not-installed", "esm-only", "no-distro-fix")
#: ``Finding.name`` of the LOW host check for an AL2023 updateinfo pass that was not read (:mod:`.distro_verdict`);
#: the summary's distro-verdict section names it too.
UPDATEINFO_CHECK = "distro-updateinfo"
#: Heads the summary's list of lower-bound raises for range findings (never staged: ``stage-fix`` edits only
#: ``==`` pins).
RANGE_PLAN_NOTE = ("`stage-fix` never edits a requirement range (it changes only `==` pins), so these rows are for a "
                   "person: raise the lower bound, or better, pin with a lock. The installed version is unknown.")


@dataclass
class Finding:
    """One problem: a vulnerable package, a stale runtime, or a host-level check."""

    kind: str                       # "package" | "range" | "runtime" | "image" | "host" | "ioc" (KIND_LABEL)
    target: str                     # repo (relative to scan root) or host name
    name: str
    version: str = ""
    ecosystem: str = ""
    scope: str = "runtime"          # "runtime" | "dev"
    severity: int = 0               # effective rank 0..4 (an unscored advisory counts as the run's unscored_as)
    fix: str = ""                   # minimal upgrade target ("" = none known)
    unfixed: int = 0                # advisories with no fixed version
    ids: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    malicious: bool = False
    distro: bool = False            # managed by the OS package manager
    count_dev: bool | None = None   # dev scope: the project's include_dev (None = the run's setting)
    detail: str = ""
    rated: int = 0                  # highest rank the advisories publish (CVSS or label); 0 = none of them does
    unscored: int = 0               # advisories with neither a CVSS vector nor a severity label
    malformed: int = 0              # advisories whose record had malformed parts, skipped (osv.quirks; R8)
    fix_hidden: int = 0             # advisories whose fix version has an unusual format (not shown, counted unfixed)
    fixed_upstream: bool = False    # name==version is gone from the same file at origin/HEAD (the checkout is behind)
    spec: str = ""                  # range: the requirement's specifier set ("" = any version); version stays ""
    partial: bool = False           # range: only part of the allowed range is affected (capped at MODERATE)
    # location -> {"label", "path", "evidence"}: a location that is not the live system (a ``SCOPE`` line: a disabled
    # tree, or node_modules nginx refuses). Information only: the finding keeps its row and grade (Rule 12).
    location_labels: dict[str, dict[str, str]] = field(default_factory=dict)
    # OS-managed package (vfr-a A2, :mod:`.distro_verdict`): what the distribution says, beside the upstream grade
    # (Rule 12): one of DISTRO_VERDICTS, or "" with distro_note saying why there is none.
    distro_verdict: str = ""
    distro_note: str = ""
    evidence: str = ""              # host: "sha256:<hex>;files=N;deny=M" of the audit's HOSTEVIDENCE lines (.known)
    kev: bool = False               # on CISA KEV (populated by :mod:`.kev`); escalates to CRITICAL and voids known entries
    epss: float | None = None       # FIRST EPSS 30-day exploitation probability (0.0–1.0), when queried
    known: str = ""                 # the known entry (.known) that covers this finding ("" = none)
    known_until: str = ""           # that entry's expiry date

    def shows_unscored(self) -> bool:
        """Return whether the severity comes from ``unscored_as`` (no advisory publishes one as high).

        Returns:
            True for a non-malicious package finding whose unscored advisories set its severity.
        """
        return bool(self.unscored) and not self.malicious and self.rated < self.severity

    def key(self) -> str:
        """Return a stable identity used to diff one run against the previous one.

        A new advisory against an already-flagged version, or a new host-check message,
        changes the key, so it is reported as NEW.

        Returns:
            ``target|kind|ecosystem|name|version|advisory ids or detail``.
        """
        tail = ",".join(sorted(self.ids)) if self.ids else self.detail
        return "|".join((self.target, self.kind, self.ecosystem, self.name.lower(), self.version, tail))


@dataclass
class Report:
    """Result of one scan (repo tree, server inventory, or a daily aggregate)."""

    target: str
    findings: list[Finding] = field(default_factory=list)
    unscannable: list[tuple[str, str]] = field(default_factory=list)   # (path, reason)
    feed_errors: list[str] = field(default_factory=list)
    checked: int = 0
    opted_out: list[str] = field(default_factory=list)   # repos the operator enrolled at level off (not scanned)
    excluded: list[str] = field(default_factory=list)    # "repo: path": manifests matching a brief's exclude_paths
    withheld: list[str] = field(default_factory=list)    # "repo: name (ecosystem)": private, not checked
    brief_off: list[str] = field(default_factory=list)   # repos whose brief says off, scanned by operator enrolment
    sources: list[str] = field(default_factory=list)     # "repo: name version from host: grade (...)": allowlisted
    #                                                       non-npm sources graded on advisory ranges (engine, E3)
    unscored_as: str = "high"                            # what an advisory without any severity counts as
    known_entries: list[dict] = field(default_factory=list)   # every known entry and its status (.known_report.apply)
    generated_at: str = field(default_factory=lambda: _dt.datetime.now(_dt.UTC).replace(microsecond=0).isoformat())

    def merge(self, other: Report) -> None:
        """Fold another report into this one (used by the daily aggregate).

        Args:
            other: Report to absorb.
        """
        self.findings += other.findings
        self.unscannable += other.unscannable
        self.feed_errors += other.feed_errors
        self.checked += other.checked
        self.opted_out += other.opted_out
        self.excluded += other.excluded
        self.withheld += other.withheld
        self.brief_off += other.brief_off
        self.sources += other.sources
        self.known_entries += other.known_entries

    def apply_unscored(self, level: str) -> None:
        """Count every unscored advisory as ``level`` (the config's ``unscored_as``), never as harmless.

        A package or range finding's severity becomes the higher of what its advisories publish and ``level``
        when any advisory is unscored; malicious findings stay critical. A partial range finding is then capped
        at MODERATE (:data:`PARTIAL_RANGE_CAP`), after the unscored rank is applied.

        Args:
            level: ``critical``, ``high``, ``moderate`` or ``low``.

        Raises:
            ValueError: An unknown level.
        """
        if level not in UNSCORED_AS:
            raise ValueError(f"unscored_as must be one of {', '.join(UNSCORED_AS)} (got {level!r})")
        self.unscored_as = level
        for f in self.findings:
            if f.kind in ("package", "range") and f.unscored and not f.malicious:
                f.severity = max(f.rated, UNSCORED_AS[level])
            if f.kind == "range" and f.partial:
                f.severity = min(f.severity, PARTIAL_RANGE_CAP)

    def unscored_findings(self) -> list[Finding]:
        """Return the findings whose severity comes from ``unscored_as`` (listed separately).

        Returns:
            Those findings, in report order.
        """
        return [f for f in self.findings if f.shows_unscored()]

    def policy_counts(self) -> dict[str, tuple[int, int]]:
        """Return, per repository, how many manifests its brief excluded and how many packages it withheld.

        Returns:
            ``{repo: (excluded manifests, withheld private packages)}``, sorted by repo.
        """
        counts: dict[str, list[int]] = {}
        for i, labels in enumerate((self.excluded, self.withheld)):
            for label in labels:
                counts.setdefault(label.partition(": ")[0], [0, 0])[i] += 1
        return {k: (v[0], v[1]) for k, v in sorted(counts.items())}

    def exit_code(self, fail_on: str = "high", include_dev: bool = False) -> int:
        """Return the shared exit code for this report.

        Args:
            fail_on: Lowest severity that fails: critical|high|moderate|low|any|none.
            include_dev: Count dev-scope package findings toward the threshold (a finding's
                ``count_dev``, set from its project's brief, overrides it).

        Returns:
            One of the module's EXIT_* codes.
        """
        if any(f.malicious or f.kind == "ioc" for f in self.findings):
            return EXIT_COMPROMISE
        if self.feed_errors:
            return EXIT_UNSCANNED
        if fail_on == "none":
            return EXIT_CLEAN
        floor = 0 if fail_on == "any" else SEVERITY_RANK.get(fail_on.upper(), 3)
        for f in self.findings:
            if f.kev:
                return EXIT_FINDINGS
            counts_dev = include_dev if f.count_dev is None else f.count_dev
            if f.known or f.distro or (f.scope == "dev" and not counts_dev):
                continue
            if f.severity >= floor:
                return EXIT_FINDINGS
        return EXIT_CLEAN

    def to_dict(self, *, private_names: bool = True) -> dict:
        """Return a JSON-serialisable form.

        Args:
            private_names: False replaces each withheld package's name with ``(private)`` (the count per
                repository stays): ``summary.json`` is read by the agent's MCP server, so it never names them.

        Returns:
            The report as plain data, tagged with the schema version.
        """
        d = asdict(self)
        if not private_names:
            d["withheld"] = [f"{label.partition(': ')[0]}: (private)" for label in self.withheld]
        d["schema_version"] = REPORT_SCHEMA_VERSION
        d["unscannable"] = [{"path": p, "reason": r} for p, r in self.unscannable]
        return d

    @classmethod
    def from_dict(cls, data: dict) -> Report:
        """Rebuild a report written by :meth:`to_dict`.

        Args:
            data: Decoded JSON.

        Returns:
            The report.
        """
        rep = cls(target=data.get("target", ""), checked=int(data.get("checked", 0)),
                  feed_errors=list(data.get("feed_errors", [])),
                  generated_at=data.get("generated_at", ""))
        level = data.get("unscored_as", "high")
        rep.unscored_as = level if level in UNSCORED_AS else "high"
        rep.unscannable = [(u["path"], u["reason"]) for u in data.get("unscannable", [])]
        rep.opted_out, rep.excluded, rep.withheld, rep.brief_off = (
            [str(i) for i in data.get(k, [])] for k in ("opted_out", "excluded", "withheld", "brief_off"))
        rep.sources = [str(i) for i in data.get("sources", [])]
        known = Finding.__dataclass_fields__
        rep.findings = [Finding(**{"malformed": 0, "fix_hidden": 0, **{k: v for k, v in f.items() if k in known}})
                        for f in data.get("findings", [])]   # an older report counted neither (R8)
        rep.known_entries = [dict(e) for e in data.get("known_entries", []) if isinstance(e, dict)]
        return rep

    def _not_live_markdown(self) -> list[str]:
        """The summary's groups of findings whose every location carries one label (vfr-e E1/E2b).

        A finding also found at a live location, or labelled by more than one record, is named apart and never
        grouped. Every grouped finding still has its own row in the tables above, with its grade.

        Returns:
            Markdown lines (none when no finding has a label).
        """
        groups: dict[tuple[str, str, str, str], list[Finding]] = {}
        apart: dict[str, list[Finding]] = {}
        for f in self.findings:
            labs = f.location_labels or {}
            if not labs:
                continue
            kinds = {(lab.get("label", ""), lab.get("path", ""), lab.get("evidence", "")) for lab in labs.values()}
            if len(kinds) == 1 and all(loc in labs for loc in f.locations):
                label, path, evidence = kinds.pop()
                groups.setdefault((f.target, label, path, evidence), []).append(f)
            else:
                apart.setdefault(f.target, []).append(f)
        if not groups and not apart:
            return []
        out = ["## On disk, not the live system (labelled, still graded)", "",
               "Each finding below keeps its row and severity in the tables above; a label explains, it does not "
               "exclude. Removing the tree, or the files, is what remediates them.", ""]
        for (target, label, path, evidence), items in sorted(groups.items()):
            worst = SEVERITY_NAME.get(max(f.severity for f in items), "?")
            text = _label_text({"label": label, "path": path, "evidence": evidence})
            out.append(f"- {_code(target)}: {_code(text)}: {len(items)} finding(s), worst {worst}")
        for target, items in sorted(apart.items()):
            names = ", ".join(sorted({f.name for f in items}, key=str.lower))
            out.append(f"- {_code(target)}: {len(items)} finding(s) also at a live location (not grouped): {names}")
        return out + [""]

    def distro_verdict_counts(self) -> dict[str, dict[str, int]]:
        """Return, per host, how many OS-managed package findings have each distro verdict (vfr-a A2).

        Only hosts with at least one judged or noted finding appear. ``none`` counts findings with a note but no
        verdict (unowned, a non-allowlisted origin, a feed error, no feed for the release).

        Returns:
            ``{host: {verdict: n, ..., "none": n}}``, every verdict present (0 when none), sorted by host.
        """
        out: dict[str, dict[str, int]] = {}
        for f in self.findings:
            if f.kind != "package" or not (f.distro_verdict or f.distro_note):
                continue
            row = out.setdefault(f.target, {**{v: 0 for v in DISTRO_VERDICTS}, "none": 0})
            row[f.distro_verdict if f.distro_verdict in DISTRO_VERDICTS else "none"] += 1
        return dict(sorted(out.items()))

    def _distro_markdown(self) -> list[str]:
        """The summary's distro-verdict section: per host, the count of each verdict and the esm-only count (OD1).

        Returns:
            Markdown lines (none when no finding has a distro verdict or note).
        """
        counts = self.distro_verdict_counts()
        unread = [f for f in self.findings if f.kind == "host" and f.name == UPDATEINFO_CHECK]
        if not counts and not unread:
            return []
        out = ["## Distro verdicts (OS-managed Python packages; upstream grade unchanged)", "",
               "Each finding keeps its upstream row and severity above; the distro verdict says whether the "
               "distribution's own package carries the fix (Ubuntu: OSV by source package; Amazon Linux 2023: the "
               "host's updateinfo). Unowned files and packages from other origins get none and are graded upstream.",
               "", "| Host | " + " | ".join(DISTRO_VERDICTS) + " | no verdict |",
               "|---|" + "---|" * (len(DISTRO_VERDICTS) + 1)]
        for host, row in counts.items():
            out.append(f"| {_code(host)} | " + " | ".join(str(row[v]) for v in (*DISTRO_VERDICTS, "none")) + " |")
        esm = ", ".join(f"{_code(host)} {row['esm-only']}" for host, row in counts.items())
        out += ["", f"**esm-only per host** (the only fix is Ubuntu Pro ESM, not enabled; operator decision OD1): "
                    f"{esm or 'none'}", ""]
        out += [f"> **{_code(f.target)}: no AL2023 distro verdicts.** {_code(f.detail)}" for f in unread]
        return out + ([""] if unread else [])

    def markdown(self, new_keys: set[str] | None = None) -> str:
        """Render the report for people.

        Args:
            new_keys: Finding keys absent from the previous run; marked **NEW**.

        Returns:
            Markdown text.
        """
        out = [f"# Vulnerability report — {self.target}", "",
               f"Generated {self.generated_at}. {self.checked} items checked; "
               f"{len(self.findings)} findings.", ""]
        if any(f.malicious or f.kind == "ioc" for f in self.findings):
            out += ["> **COMPROMISE INDICATORS / MALICIOUS PACKAGES PRESENT.** Do not upgrade in place: "
                    "isolate the machine, rebuild it, and rotate every credential it could reach.", ""]
        unscored = self.unscored_findings()
        if unscored:
            out += [f"> **{len(unscored)} finding(s) UNSCORED**: no advisory gives a CVSS vector or a severity label; "
                    f"each counts as {self.unscored_as.upper()} (`unscored_as`) — see *Unscored advisories*.", ""]
        malformed = sum(f.malformed or 0 for f in self.findings)
        if malformed:
            out += [f"> {malformed} advisory record(s) from OSV were malformed: their unreadable parts were skipped, "
                    "so a fix may be missing (see each finding's notes).", ""]
        if self.feed_errors:
            out += ["> **Partially unscanned** — a feed failed; absence of findings proves nothing for:", ""]
            out += [f"> - {e}" for e in self.feed_errors] + [""]
        groups: dict[str, list[Finding]] = {}
        for f in sorted(self.findings, key=lambda f: (f.target, -f.severity, f.kind, f.name.lower())):
            groups.setdefault(f.target, []).append(f)
        for target, items in groups.items():
            out += [f"## {target}", "", "| | Severity | Kind | Item | Installed | Upgrade to | Notes |",
                    "|---|---|---|---|---|---|---|"]
            for f in items:
                mark = "**NEW**" if new_keys is not None and f.key() in new_keys else ""
                sev = "**MALICIOUS**" if f.malicious else (
                    f"UNSCORED (as {SEVERITY_NAME.get(f.severity, '?')})" if f.shows_unscored()
                    else SEVERITY_NAME.get(f.severity, "?"))
                if f.known and not f.malicious:
                    sev = f"known until {_code(f.known_until)} ({sev})"
                item = f"{f.name} ({f.ecosystem})" if f.ecosystem else f.name
                if f.kind == "range":
                    item = f"{f.name} `{f.spec or 'any version'}` ({f.ecosystem})"
                notes = []
                if f.known:
                    notes.append(f"known entry {_code(f.known)} (see *Known findings*)")
                if f.scope == "dev":
                    notes.append("dev-only" + {True: " (counted: project brief)",
                                               False: " (not counted: project brief)"}.get(f.count_dev, ""))
                if f.distro:
                    notes.append("OS-managed: apply OS security updates")
                if f.distro_verdict:
                    notes.append(f"distro: {f.distro_verdict} ({_code(f.distro_note)})")
                elif f.distro_note:
                    notes.append(_code(f.distro_note))
                if f.unfixed - (f.fix_hidden or 0) > 0:
                    notes.append(f"{f.unfixed - (f.fix_hidden or 0)} advisory(ies) without a fix")
                if f.fix_hidden:
                    notes.append(f"{f.fix_hidden} advisory(ies): fix version not shown (unusual format)")
                if f.malformed:
                    notes.append(f"{f.malformed} advisory record(s) malformed (unreadable parts skipped)")
                if f.unscored and not f.malicious:
                    notes.append(f"{f.unscored} advisory(ies) unscored")
                if f.ids:
                    notes.append(f"{len(f.ids)}: {', '.join(f.ids[:3])}{'…' if len(f.ids) > 3 else ''}")
                if f.detail:
                    notes.append(f.detail)
                if f.locations:
                    notes.append("at " + ", ".join(f"`{loc}`" for loc in f.locations[:2]))
                live = [loc for loc in f.locations if loc not in (f.location_labels or {})]
                for loc, lab in sorted((f.location_labels or {}).items()):
                    notes.append(f"not live: {_code(loc)} {_code(_label_text(lab))}")
                if f.location_labels and live:
                    notes.append(f"also at {len(live)} live location(s)")
                if f.fixed_upstream:   # last, so the existing notes keep their place
                    notes.append("fixed upstream (checkout behind)")
                fix = f">={f.fix}" if f.kind == "range" and f.fix else _fix_cell(f.fix)
                out.append(f"| {mark} | {sev} | {KIND_LABEL.get(f.kind, f.kind)} | {item} | {f.version} | {fix} "
                           f"| {'; '.join(notes)} |")
            out.append("")
        out += self._not_live_markdown()
        out += self._distro_markdown()
        raises = [f for f in self.findings if f.kind == "range" and f.fix and f.locations]
        if raises:
            out += ["## Requirement ranges — plan-only (no staged edit)", "", RANGE_PLAN_NOTE, ""]
            out += [f"- {_code(f.target)}: raise the lower bound in {_code(f.locations[0])}: "
                    f"`{f.name}{f.spec}` → `{f.name}>={f.fix}`" for f in raises] + [""]
        if unscored:
            out += ["## Unscored advisories (no CVSS vector or severity label)", "",
                    f"Counted as {self.unscored_as.upper()} toward the exit threshold (`unscored_as`); "
                    "read the advisory to rate it.", ""]
            out += [f"- `{f.target}`: {f.name} {f.version} — {', '.join(f.ids[:5])}" for f in unscored] + [""]
        if self.sources:
            out += ["## Allowlisted non-npm sources (graded on advisory ranges)", "",
                    "Installed from a publisher's own host, not the npm registry: each is graded fixed, vulnerable or "
                    "unknown against the npm advisories' affected ranges; unknown is never clean.", ""]
            out += [f"- {_code(s)}" for s in self.sources] + [""]
        if self.unscannable:
            out += ["## Not scannable (no exact versions)", ""]
            out += [f"- `{p}` — {r}" for p, r in self.unscannable] + [""]
        private = [(repo, n) for repo, (_e, n) in self.policy_counts().items() if n]
        for title, items in (("Opted out (operator enrolment: level off)", [f"`{i}`" for i in self.opted_out]),
                             ("Brief says off; scanned by operator enrolment", [f"`{i}`" for i in self.brief_off]),
                             ("Excluded by the project brief (exclude_paths)", [f"`{i}`" for i in self.excluded]),
                             # names never appear here: this text reaches the agent (get_summary)
                             ("Not checked (private, per the project brief)",
                              [f"`{repo}`: {n} package(s)" for repo, n in private])):
            if items:
                out += [f"## {title}", ""] + [f"- {i}" for i in items] + [""]
        return "\n".join(out)


def _label_text(lab: dict[str, str]) -> str:
    """One location label as text: ``disabled tree <path>, inert since <date>`` or ``<label> (<evidence>)``."""
    label, path, evidence = (str(lab.get(k, "")) for k in ("label", "path", "evidence"))
    if label == "disabled":
        return f"disabled tree {path}, {evidence}"
    return f"{label} ({evidence})" if evidence else label


def _code(text: object) -> str:
    """``text`` as an inline code span that cannot break its line or span (repository paths are untrusted)."""
    return "`" + "".join("?" if c in "`|" or ord(c) < 32 or ord(c) == 127 else c for c in str(text)) + "`"


def new_finding_keys(current: Report, previous: Report | None) -> set[str]:
    """Return keys of findings present now but not in ``previous``.

    Args:
        current: This run.
        previous: The prior run, or None on the first run (everything is new).

    Returns:
        Set of :meth:`Finding.key` values.
    """
    before = {f.key() for f in previous.findings} if previous else set()
    return {f.key() for f in current.findings} - before


def _fix_cell(fix: str | None) -> str:
    """Render the "Upgrade to" cell, marking a pre-release target (e.g. an advisory whose fixed event is an rc)."""
    if not fix:
        return "—"
    if is_prerelease(fix):
        return f"{fix} (pre-release; the advisory names no stable fix)"
    return fix
