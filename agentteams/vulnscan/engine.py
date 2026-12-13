"""Turn dependencies, runtimes and host checks into a :class:`~agentteams.vulnscan.report.Report`.

The engine has three entry points over one analysis path:

- :func:`scan_path`: manifests under a directory (repositories);
- :func:`scan_inventory`: the tab-separated lines a server-kit audit prints;
- :func:`local_runtimes`: the :data:`runtimes.PRODUCTS` found on the machine running the scan.

With ``unpinned_ranges`` (off by default), :func:`scan_path` also checks the ranges of Python requirements that
have no exact pin (:func:`analyze_ranges`, :mod:`.specifiers`).

Server inventory line formats (one per line; anything else is ignored):

| Prefix | Fields (tab-separated) |
|---|---|
| ``INV`` | ecosystem, name, version, location |
| ``RUNTIME`` | kind (a ``runtimes.PRODUCTS`` key; any other is unscannable), version, path, manager |
| ``OSREL`` | os-release ``ID``, ``VERSION_ID``, ``PRETTY_NAME`` (an ``ID`` not in ``runtimes.OS_PRODUCTS`` is unscannable) |
| ``ESM`` | esm-infra, esm-apps: ``enabled``, ``disabled`` or ``unknown`` (Ubuntu Pro, from its status file) |
| ``HOSTCHECK`` | severity, message |
| ``HOSTEVIDENCE`` | digest (hex), files, deny rules: evidence for the ``HOSTCHECK`` it directly follows |
| ``IOC`` | message |
| ``SCOPE`` | path, label, match (``tree`` or ``exact``), evidence: a location that is not the live system |
| ``PYSITE`` | site-packages location, interpreter line ``X.Y`` |
| ``DISTROPKG`` | location, name, version, owning package, source package, its version, origin |
| ``AUTOUPD`` | manager, key, value: automatic-update settings and package-list age |
| ``UPDATEINFO`` | pass (``installed`` / ``available``), ALAS advisory, CVE, package NEVRA (dnf hosts; ``L1-audit.sh`` ``dnf_updateinfo``) |
| ``UPDATEINFOREAD`` | pass, ``ok`` or ``failed``: whether that dnf updateinfo pass read the host's cache |

A ``HOSTEVIDENCE`` line becomes that host check's :attr:`.report.Finding.evidence` (:func:`host_evidence`): the
audit's one digest over every hit file's HMAC (a random per-host key that never leaves the host) and every nginx
``deny`` rule, so a known entry (:mod:`.known`) keyed on it voids when a file or the deny rule changes. No per-file
value is ever printed.

A ``RUNTIME`` manager of ``pkg:<name>`` (or ``pkg:<name>:universe``) is a package from an allowlisted
distribution archive; ``repo:<host>:<name>`` and ``repo:unknown:<name>`` come from anywhere else and are
judged against upstream versions (:func:`runtimes.evaluate`).

An end-of-life OS release is a HIGH ``host`` finding named ``os-release``. Ubuntu's endoflife.date ``eol``
is the end of *standard* support, so an Ubuntu release past it whose ESM has not ended is judged on the
``ESM`` line: esm-infra not enabled (or no line) is HIGH; esm-infra enabled is LOW, or MODERATE when a
universe package (``pkg:<name>:universe``) runtime is present without esm-apps. When whether its ESM still runs is
unknown (no extended-support data), it is HIGH, "ESM state unknown", whatever the ``ESM`` line says.

A ``SCOPE`` line labels finding locations (:attr:`Finding.location_labels`): ``disabled`` for a renamed tree nothing
references any more, ``on-disk-not-served`` for an npm location nginx refuses. A label changes no row and no grade
(Rule 12). A ``PYSITE`` line whose interpreter line is end-of-life, with packages there whose fix release's
``requires_python`` excludes that line, gives a HIGH ``runtime`` finding (:func:`held_by_interpreter`).

``DISTROPKG`` lines give each OS-managed PyPI finding a distro verdict beside its upstream grade
(:mod:`.distro_verdict`, plan vfr-a A2): Ubuntu from OSV by source package, Amazon Linux 2023 from ``UPDATEINFO``.
"""

from __future__ import annotations

import concurrent.futures as _cf
import os
import re
import shutil
import subprocess
import tomllib
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from agentteams.vulnscan import (_http, actions, distro_verdict, images, offnpm_sources, osv, private_sources,
                                 project_policy, runtimes, specifiers)
from agentteams.vulnscan.manifests import REQ_SCAN_NAME, Dep, Manifest, discover, parse
from agentteams.vulnscan.report import OS_RELEASE, PARTIAL_RANGE_CAP, Finding, Report
from agentteams.vulnscan.versions import version_key

#: Python package locations owned by the OS package manager (dpkg / rpm).
DISTRO_LOCATION = re.compile(r"^/usr/lib(64)?/python3[^/]*/(dist|site)-packages/?$|^/usr/lib/python3/dist-packages/?$")
#: Rank of an advisory with neither a CVSS vector nor a label until ``Report.apply_unscored`` (HIGH).
UNSCORED_DEFAULT = osv.UNSCORED_AS["high"]
#: Distinct unpinned requirement names one :func:`scan_path` sends to OSV; the rest are a coverage note.
UNPINNED_QUERY_LIMIT = 500
#: Advisory records one :func:`scan_path` fetches for unpinned ranges; the rest are "not judged".
UNPINNED_DETAIL_LIMIT = 2000
#: Coverage note of a manifest whose ranges were checked (it stays unscannable: nothing installed is known).
RANGES_NOTE = ("ranges checked against advisories: {n} direct requirement(s); the installed versions and transitive "
               "dependencies are not known, so pin with a lock for full coverage")


def repo_of(path: Path, root: Path) -> str:
    """Return the repository (nearest ancestor holding ``.git``) of ``path``, relative to ``root``.

    Args:
        path: A file under ``root``.
        root: Scan root.

    Returns:
        Relative repo path (``"."`` for the root itself), or the parent dir when no repo is found.
    """
    for parent in [path.parent, *path.parent.parents]:
        if (parent / ".git").exists():
            try:
                rel = parent.relative_to(root)
            except ValueError:
                return str(parent)
            return str(rel) or "."
        if parent == root:
            break
    try:
        return str(path.parent.relative_to(root)) or "."
    except ValueError:
        return str(path.parent)


def _details_or_none(vuln_id: str) -> dict | None:
    """Fetch one advisory; None (reported as unscanned by the caller) when it cannot be read."""
    try:
        return osv.details(vuln_id)
    except _http.FeedError:
        return None


def analyze(deps: list[tuple[str, Dep]], report: Report, *, distro_check: bool = False,
            dev_policy: dict[str, bool] | None = None) -> None:
    """Look up every (target, dep) in OSV and append findings to ``report``.

    Args:
        deps: (target label, dependency) pairs.
        report: Report to extend; feed failures land in ``report.feed_errors``. Advisory
            details that fail in the parallel fetch are retried once, sequentially.
        distro_check: Mark Python packages in OS-managed locations as ``distro``.
        dev_policy: Per target, whether its dev-only findings count toward the exit threshold
            (a project's ``include_dev``); targets not listed follow the caller's setting.
    """
    dev_policy = dev_policy or {}
    by_key: dict[osv.Key, list[tuple[str, Dep]]] = defaultdict(list)
    for target, d in deps:
        by_key[(d.ecosystem, d.name, d.version)].append((target, d))
    report.checked += len(by_key)
    try:
        hits = osv.vulnerable_ids(by_key)
    except _http.FeedError as exc:
        report.feed_errors.append(f"OSV query for {report.target}: {exc}")
        return
    fetched = _fetch_details(sorted({i for ids in hits.values() for i in ids}), report)
    for key, ids in hits.items():
        eco, name, ver = key
        records = [fetched[i] for i in ids if fetched.get(i) is not None]
        ranks = [osv.severity(r) for r in records]
        rated = max(ranks, default=0)
        # unscored: neither a CVSS vector nor a label, or the record could not be read (also a feed error)
        unscored = ranks.count(0) + len(ids) - len(records)
        sev = max(rated, UNSCORED_DEFAULT if unscored else 0)
        known = [i for i in ids if fetched.get(i) is not None]
        fix, unfixed = osv.minimal_fix(known, eco, name, ver) if known else (None, 0)
        malformed, hidden = osv.quirks(known, eco, name, ver)   # R8: counted in the report, never silent
        malicious = any(osv.is_malicious(i) for i in ids)
        per_target: dict[str, list[Dep]] = defaultdict(list)
        for target, d in by_key[key]:
            per_target[target].append(d)
        for target, ds in per_target.items():
            locs = sorted({d.source for d in ds})
            distro = distro_check and eco == "PyPI" and all(DISTRO_LOCATION.fullmatch(loc) for loc in locs)
            scope = "runtime" if any(d.scope == "runtime" for d in ds) else "dev"
            report.findings.append(Finding(
                kind="package", target=target, name=name, version=ver, ecosystem=eco, scope=scope,
                severity=4 if malicious else sev, fix=fix or "", unfixed=unfixed, ids=ids,
                locations=locs, malicious=malicious, distro=distro, rated=rated, unscored=unscored,
                malformed=malformed, fix_hidden=hidden,
                count_dev=dev_policy.get(target) if scope == "dev" else None,
                detail="MALICIOUS package version (OSV MAL-*)" if malicious else ""))


#: An npm dependency resolved from an allowlisted non-npm source: (target label, dependency, the source row).
SourceItem = tuple[str, Dep, offnpm_sources.Source]


def analyze_sources(items: list[SourceItem], report: Report, *,
                    dev_policy: dict[str, bool] | None = None) -> None:
    """Grade npm dependencies installed from allowlisted non-npm sources on their advisories' ranges (vfr-e.E3).

    Each distinct name goes to OSV without a version (:func:`osv.package_ids`), and every advisory is judged
    against the installed version (:func:`offnpm_sources.judge`). The entry is then ``fixed``, ``vulnerable``
    or ``unknown`` (:data:`offnpm_sources.GRADES`):

    - ``vulnerable`` or ``unknown``: a ``package`` finding at the advisories' severity, as :func:`analyze` makes
      one, its detail naming the source, the grade and each unknown advisory's reason; an unknown advisory counts
      as one without a fix;
    - ``fixed`` (or no advisory at all): no finding.

    Every entry, whatever its grade, is listed in ``report.sources`` ("<target>: <name> <version> from <host>:
    <grade> ..."), so none is silently clean. A feed failure goes to ``report.feed_errors`` (never clean).

    Args:
        items: The dependencies, each with its matching :class:`offnpm_sources.Source`.
        report: Report to extend; ``checked`` counts the distinct (name, version, source) entries.
        dev_policy: Per target, the project's ``include_dev``.
    """
    dev_policy = dev_policy or {}
    by_key: dict[tuple[str, str, str], list[SourceItem]] = defaultdict(list)
    for it in items:
        by_key[(it[1].name, it[1].version, it[2].host)].append(it)
    report.checked += len(by_key)
    try:
        hits = osv.package_ids(sorted({("npm", name) for name, _v, _h in by_key}))
    except _http.FeedError as exc:
        report.feed_errors.append(f"OSV query for {report.target} (allowlisted non-npm sources): {exc}")
        for (name, ver, host), group in sorted(by_key.items()):
            for target in sorted({t for t, _d, _s in group}):
                report.sources.append(f"{target}: {name} {ver} from {host}: unknown (the OSV query failed)")
        return
    fetched = _fetch_details(sorted({i for ids in hits.values() for i in ids}), report)
    for (name, ver, host), group in sorted(by_key.items()):
        src = group[0][2]
        ids = hits.get(("npm", name), [])
        affected: list[tuple[str, str]] = []   # (id, fix or "")
        unknown: list[tuple[str, str]] = []    # (id, why)
        for vid in ids:
            rec = fetched.get(vid)
            verdict, info = (offnpm_sources.judge(rec, name, ver) if rec is not None
                             else ("unknown", "advisory record unavailable"))
            if verdict == "affected":
                affected.append((vid, info))
            elif verdict == "unknown":
                unknown.append((vid, info))
        fixed, vulnerable, unknown_grade = offnpm_sources.GRADES
        grade = vulnerable if affected else unknown_grade if unknown else fixed
        counted = (f"{len(affected)} affected, {len(unknown)} unknown, of {len(ids)} advisory(ies) judged on "
                   "their ranges" if ids else "no advisory names the package")
        for target in sorted({t for t, _d, _s in group}):
            report.sources.append(f"{target}: {name} {ver} from {host}: {grade} ({counted})")
        if grade == fixed:
            continue
        per_target: dict[str, list[Dep]] = defaultdict(list)
        for target, d, _s in group:
            per_target[target].append(d)
        flagged = [v for v, _i in affected] + [v for v, _i in unknown]
        records = [fetched[v] for v in flagged if fetched.get(v) is not None]
        ranks = [osv.severity(r) for r in records]
        rated = max(ranks, default=0)
        unscored = ranks.count(0) + len(flagged) - len(records)
        malicious = any(osv.is_malicious(v) for v, _i in affected)
        fixes = [f for _v, f in affected if f]
        why = "; ".join(f"{v}: {i}" for v, i in unknown[:3]) + ("; …" if len(unknown) > 3 else "")
        detail = (f"resolved from {host} (allowlisted non-npm source, {src.publisher}); graded on the npm "
                  f"advisories' ranges: {grade}" + (f" — unknown: {why}" if unknown else ""))
        for target, ds in sorted(per_target.items()):
            scope = "runtime" if any(d.scope == "runtime" for d in ds) else "dev"
            report.findings.append(Finding(
                kind="package", target=target, name=name, version=ver, ecosystem="npm", scope=scope,
                severity=4 if malicious else max(rated, UNSCORED_DEFAULT if unscored else 0),
                fix=max(fixes, key=version_key) if fixes else "",
                unfixed=len(flagged) - len(fixes), ids=sorted(flagged), locations=sorted({d.source for d in ds}),
                malicious=malicious, rated=rated, unscored=unscored,
                count_dev=dev_policy.get(target) if scope == "dev" else None,
                detail="MALICIOUS package version (OSV MAL-*); " + detail if malicious else detail))


@dataclass
class RangeItem:
    """One unpinned direct requirement to check (:func:`analyze_ranges`)."""

    target: str                       # repository label, as for findings
    location: str                     # manifest path relative to the scan root
    req: specifiers.Requirement


def _fetch_details(ids: list[str], report: Report) -> dict[str, dict | None]:
    """Fetch advisories in parallel, retry failures once in order, and record the ones still missing."""
    with _cf.ThreadPoolExecutor(max_workers=8) as pool:
        fetched = dict(zip(ids, pool.map(_details_or_none, ids)))
    for vid in sorted(i for i, rec in fetched.items() if rec is None):
        fetched[vid] = _details_or_none(vid)   # one sequential retry: parallel failures are often transient
    missing = sorted(i for i, rec in fetched.items() if rec is None)
    if missing:
        report.feed_errors.append(f"OSV details unavailable for {len(missing)} advisory(ies): {', '.join(missing[:5])}")
    return fetched


def analyze_ranges(items: list[RangeItem], report: Report, *, dev_policy: dict[str, bool] | None = None,
                   query_limit: int = UNPINNED_QUERY_LIMIT,
                   detail_limit: int = UNPINNED_DETAIL_LIMIT) -> dict[str, list[str]]:
    """Check unpinned requirement ranges against every advisory OSV holds for their names; extend ``report``.

    Each distinct name goes to OSV without a version (:func:`osv.package_ids`). Each advisory's affected ranges
    (:func:`osv.affected_intervals`) are intersected with the requirement's specifier set
    (:func:`specifiers.judge`). Findings are of kind ``range``, with ``version`` empty and ``spec`` set, one per
    requirement and class:

    - a ``MAL-*`` advisory the range overlaps: CRITICAL, ``malicious`` False (no install is confirmed), detail
      "range admits known-malicious versions; check what is installed";
    - advisories that affect every allowed version: at their severity;
    - advisories that affect part of the range: at their severity capped at MODERATE (``partial``), with
      ``fix`` the lower bound that clears them, when known.

    Args:
        items: The requirements to check.
        report: Report to extend: ``checked`` counts the names queried, a feed failure goes to ``feed_errors``
            (never clean).
        dev_policy: Per target, the project's ``include_dev``.
        query_limit: Most names queried (:data:`UNPINNED_QUERY_LIMIT`).
        detail_limit: Most advisory records fetched (:data:`UNPINNED_DETAIL_LIMIT`).

    Returns:
        Per manifest location, notes for its coverage entry (caps reached, advisories not judged, a feed failure).
    """
    dev_policy = dev_policy or {}
    notes: dict[str, list[str]] = defaultdict(list)
    names = sorted({("PyPI", it.req.name) for it in items})
    queried, over = names[:query_limit], set(names[query_limit:])
    for loc in sorted({it.location for it in items if ("PyPI", it.req.name) in over}):
        n = sum(1 for it in items if it.location == loc and ("PyPI", it.req.name) in over)
        notes[loc].append(f"partial: {n} requirement(s) over the query cap ({query_limit}), not checked")
    report.checked += len(queried)
    try:
        hits = osv.package_ids(queried)
    except _http.FeedError as exc:
        report.feed_errors.append(f"OSV range query for {report.target}: {exc}")
        for loc in sorted({it.location for it in items}):
            notes[loc].append("ranges not checked: the OSV query failed")
        return notes
    ids_all = sorted({i for ids in hits.values() for i in ids})
    fetched = _fetch_details(ids_all[:detail_limit], report)
    capped = set(ids_all[detail_limit:])
    for it in items:
        if ("PyPI", it.req.name) in over:
            continue
        ids = hits.get(("PyPI", it.req.name), [])
        mal: list[str] = []
        whole: list[tuple[str, dict]] = []
        part: list[tuple[str, dict, specifiers.Judgement]] = []
        not_judged = over_cap = 0
        for vid in ids:
            if vid in capped:
                over_cap += 1
                continue
            rec = fetched.get(vid)
            if rec is None:
                continue   # recorded as a feed error: the run is partially unscanned
            ivs = osv.affected_intervals(rec, "PyPI", it.req.name)
            if ivs is None:
                not_judged += 1
                continue
            j = specifiers.judge(it.req.spec, ivs)
            if j.verdict == "none":
                continue
            if osv.is_malicious(vid):
                mal.append(vid)
            elif j.verdict == "whole":
                whole.append((vid, rec))
            else:
                part.append((vid, rec, j))
        if not_judged:
            notes[it.location].append(f"{it.req.name}: {not_judged} advisory(ies) not judged (unknown range event, "
                                      "GIT-only or malformed range)")
        if over_cap:
            notes[it.location].append(f"partial: {it.req.name}: {over_cap} advisory(ies) over the detail cap "
                                      f"({detail_limit}), not judged")
        _range_findings(it, mal, whole, part, report, dev_policy)
    return notes


def _range_findings(it: RangeItem, mal: list[str], whole: list[tuple[str, dict]],
                    part: list[tuple[str, dict, specifiers.Judgement]], report: Report,
                    dev_policy: dict[str, bool]) -> None:
    """Append the (at most three) range findings of one requirement: malicious, whole range, part of it."""
    req = it.req
    spec = req.spec.text or "any version"
    marker = "; environment marker ignored (judged for every environment)" if req.marker else ""
    base = {"kind": "range", "target": it.target, "name": req.name, "ecosystem": "PyPI", "scope": req.scope,
            "spec": req.spec.text, "locations": [it.location],
            "count_dev": dev_policy.get(it.target) if req.scope == "dev" else None}
    if mal:
        report.findings.append(Finding(**base, severity=4, rated=4, ids=sorted(mal),
                                       detail="range admits known-malicious versions; check what is installed" + marker))
    if whole:
        ranks = [osv.severity(rec) for _v, rec in whole]
        rated, unscored = max(ranks), ranks.count(0)
        report.findings.append(Finding(
            **base, severity=max(rated, UNSCORED_DEFAULT if unscored else 0), rated=rated, unscored=unscored,
            ids=sorted(v for v, _r in whole), detail=f"every version `{spec}` allows is affected" + marker))
    if part:
        ranks = [osv.severity(rec) for _v, rec, _j in part]
        rated, unscored = max(ranks), ranks.count(0)
        raises = [j.raise_to for _v, _r, j in part]
        fix = max(raises, key=version_key) if all(raises) else ""
        if fix and not osv.FIX_VERSION.fullmatch(fix):
            fix = ""
        overlap = " or ".join(_shown(iv) for iv in specifiers.merge(o for _v, _r, j in part for o in j.overlap))
        report.findings.append(Finding(
            **base, severity=min(max(rated, UNSCORED_DEFAULT if unscored else 0), PARTIAL_RANGE_CAP), rated=rated,
            unscored=unscored, partial=True, fix=fix, unfixed=sum(1 for r in raises if not r),
            ids=sorted(v for v, _r, _j in part),
            detail=f"`{spec}` allows vulnerable versions `{overlap}`; the installed version is unknown" + marker))


def _shown(iv: specifiers.Interval) -> str:
    """Return an interval for a report, or ``(unusual versions)`` when a bound from the feed is not plain version text."""
    plain = all(b is None or osv.FIX_VERSION.fullmatch(b) for b in (iv.lo, iv.hi))
    return iv.text() if plain else "(unusual versions)"


def _range_file(path: Path, m: Manifest, repo: Path) -> specifiers.RangeFile | None:
    """Return the unpinned requirements of an unscannable Python manifest, or None when it has none to check."""
    if REQ_SCAN_NAME.fullmatch(path.name) and not m.deps and m.unpinned:
        return specifiers.read_requirements(path, repo)
    if path.name == "pyproject.toml" and m.unscannable and not m.unscannable.startswith("could not parse"):
        siblings = [p for p in path.parent.iterdir() if REQ_SCAN_NAME.fullmatch(p.name) and p.is_file()]
        return specifiers.read_pyproject(path, [d.name for d in m.deps]
                                         + [d.name for s in siblings for d in parse(s).deps])
    return None


#: Unscannable reason of a ``gradle.lockfile`` read without the opt-in (re-exported).
GRADLE_OPT_IN = private_sources.GRADLE_OPT_IN


def scan_path(root: Path, *, include_worktrees: bool = False, exclude: Iterable[str | Path] = (),
              opted_out: Iterable[str | Path] = (), gradle_lockfiles: bool = False,
              unpinned_ranges: bool = False) -> Report:
    """Scan every manifest under ``root``: the operator decides what is checked, each brief narrows what is sent.

    The operator's choices come first and apply before any manifest is read: a manifest inside an
    ``exclude`` path is never read or queried (and not listed: the operator chose it), and a repository in
    ``opted_out`` (enrolled by the operator at ``off``) is skipped and listed under ``opted_out``.

    A container manifest (Dockerfile, compose file) has its base images judged (:mod:`.images`); it stays
    listed unscannable, because the image contents are not scanned.

    Each repository's ``vulnerability_scanning`` block (:mod:`.project_policy`) then narrows what leaves
    the machine, never what is checked: ``level: off`` does **not** skip a repository the operator asked to
    scan (it is scanned and listed under ``brief_off``, a mismatch); manifests matching ``exclude_paths``
    are skipped (``excluded``, ``"<repo>: <path in repo>"``); packages matching ``private_packages`` are never
    sent to OSV (``withheld``, ``"<repo>: <name> (<ecosystem>)"``); ``include_dev`` decides whether the
    repository's dev-only findings count.

    An npm lockfile entry whose ``resolved`` URL is on an allowlisted non-npm source (:mod:`.offnpm_sources`, e.g.
    SheetJS's CDN ``xlsx``) is graded on its advisories' ranges instead (:func:`analyze_sources`) and listed in
    ``sources``; any other entry is queried by exact version.

    The repository's own tooling withholds names too (:mod:`.private_sources`): Go modules matching
    ``GOPRIVATE`` / ``GONOPROXY`` / ``GONOSUMDB``, every NuGet package of a repository whose ``nuget.config`` names
    a non-nuget.org source, and pnpm/Bun names in an ``.npmrc`` scope with a non-npmjs registry. A
    ``gradle.lockfile`` is read only with ``gradle_lockfiles`` (otherwise unscannable, :data:`GRADLE_OPT_IN`).

    With ``unpinned_ranges``, a Python manifest without exact pins (a ``requirements*`` file of ranges only, a
    ``pyproject.toml`` with no lock) also has its direct requirements' ranges checked (:func:`analyze_ranges`).
    It stays *unscannable*, with :data:`RANGES_NOTE` as its reason. The same brief rules apply, and more is
    withheld: a whole file that names a package index (``withheld``, ``"<repo>: <path in repo> (private
    index)"``, :mod:`.specifiers`), and each ``private_packages`` name.

    Args:
        root: Repository or parent directory.
        include_worktrees: Also scan linked worktrees (normally duplicates).
        exclude: The operator's ``exclude`` paths (``~`` allowed); symlinks are resolved on both sides.
        opted_out: Repository paths the operator enrolled at ``off``.
        gradle_lockfiles: Read ``gradle.lockfile`` files (off by default).
        unpinned_ranges: Check unpinned Python requirement ranges (default False; sends their names to OSV).

    Returns:
        The report; targets are repositories relative to ``root``.
    """
    root = root.resolve()
    report = Report(target=str(root))
    deps: list[tuple[str, Dep]] = []
    source_items: list[SourceItem] = []   # npm entries resolved from an allowlisted non-npm source (E3)
    policies = project_policy.PolicyCache()
    dev_policy: dict[str, bool] = {}
    ranges: list[RangeItem] = []
    range_files: dict[str, list[int]] = {}   # location -> [unscannable index, requirements kept, unchecked, unread]
    index_files: dict[str, list[tuple[Path, Path]]] = defaultdict(list)   # target -> (file, repo): P-s1
    excl = [Path(os.path.realpath(Path(x).expanduser())) for x in exclude]
    off = {Path(os.path.realpath(Path(x).expanduser())) for x in opted_out}
    sources = private_sources.PrivateSources(root)
    for path in discover(root, include_worktrees=include_worktrees):
        real = Path(os.path.realpath(path))
        if any(x == real or x in real.parents for x in excl):
            continue   # the operator's exclusion: never read, never queried
        rel = str(path.relative_to(root))
        target = repo_of(path, root)
        repo = project_policy.repo_dir(path, root)
        if Path(os.path.realpath(repo)) in off:
            if target not in report.opted_out:
                report.opted_out.append(target)
            continue
        pol = policies.get(repo)
        if pol.level == "off" and target not in report.brief_off:
            report.brief_off.append(target)   # a brief cannot switch off what the operator scans
        in_repo = path.relative_to(repo).as_posix()
        if unpinned_ranges and (REQ_SCAN_NAME.fullmatch(path.name) or path.name == "pyproject.toml"):
            index_files[target].append((path, repo))   # brief-excluded too: it still names the repository's index
        if pol.exclude_paths and project_policy.is_excluded(in_repo, pol.exclude_paths):
            report.excluded.append(f"{target}: {in_repo}")
            continue
        if path.name == "gradle.lockfile" and not gradle_lockfiles:
            report.unscannable.append((rel, GRADLE_OPT_IN))
            continue
        if actions.is_workflow(path):
            if pol.include_dev is not None:
                dev_policy[target] = pol.include_dev
            for d in actions.scan_workflow(path, rel, target, report):
                if pol.private_packages and project_policy.is_private(d.name, pol.private_packages, d.ecosystem):
                    label = f"{target}: {d.name} ({d.ecosystem})"
                    if label not in report.withheld:
                        report.withheld.append(label)
                else:
                    deps.append((target, d))
            continue
        m = parse(path)
        if images.is_container_manifest(path.name):   # base images judged; the layer contents stay unscanned
            images.scan_manifest(path, rel, target, report)
        elif m.unscannable:
            report.unscannable.append((rel, m.unscannable))
        if pol.include_dev is not None:
            dev_policy[target] = pol.include_dev
        if unpinned_ranges and m.unscannable:
            _collect_ranges(path, m, repo, rel, f"{target}: {in_repo}", target, pol.private_packages, ranges,
                            range_files, report)
        for d in m.deps:
            if (pol.private_packages and project_policy.is_private(d.name, pol.private_packages, d.ecosystem)) \
                    or sources.is_private(repo, path.name, d.ecosystem, d.name):
                label = f"{target}: {d.name} ({d.ecosystem})"
                if label not in report.withheld:
                    report.withheld.append(label)
            elif d.ecosystem == "npm" and d.resolved and (src := offnpm_sources.match(d.name, d.version, d.resolved)):
                source_items.append((target, Dep(d.ecosystem, d.name, d.version, d.scope, rel, d.resolved), src))
            else:
                deps.append((target, Dep(d.ecosystem, d.name, d.version, d.scope, rel)))
    analyze(deps, report, dev_policy=dev_policy)
    if source_items:
        analyze_sources(source_items, report, dev_policy=dev_policy)
    ranges = _withhold_index_repos(root, index_files, ranges, range_files, report)
    if ranges:
        notes = analyze_ranges(ranges, report, dev_policy=dev_policy)
        _note_ranges(report, range_files, notes)
    return report


def _collect_ranges(path: Path, m: Manifest, repo: Path, rel: str, label: str, target: str,
                    private: tuple[str, ...], ranges: list[RangeItem], range_files: dict[str, list[int]],
                    report: Report) -> None:
    """Read one unscannable manifest's unpinned requirements into ``ranges``, withholding what must stay local."""
    try:
        rf = _range_file(path, m, repo)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, ValueError) as exc:
        report.unscannable[-1] = (rel, f"{m.unscannable}; ranges not read: {type(exc).__name__}")
        return
    if rf is None:
        return
    if rf.private_index:
        report.withheld.append(f"{label} (private index)")
        report.unscannable[-1] = (rel, f"{m.unscannable}; ranges not checked: it names a package index, so its "
                                       "names stay local")
        return
    kept = 0
    for req in rf.reqs:
        if private and project_policy.is_private(req.name, private, "PyPI"):
            name = f"{target}: {req.name} (PyPI)"
            if name not in report.withheld:
                report.withheld.append(name)
            continue
        ranges.append(RangeItem(target, rel, req))
        kept += 1
    range_files[rel] = [len(report.unscannable) - 1, kept, rf.unchecked, rf.unreadable]


#: Coverage note of an unpinned-range file withheld because another file of its repository names an index.
REPO_INDEX_NOTE = ("ranges not checked: a requirements file or pyproject.toml in this repository names a package "
                   "index, so its names stay local")


def _withhold_index_repos(root: Path, index_files: dict[str, list[tuple[Path, Path]]], ranges: list[RangeItem],
                          range_files: dict[str, list[int]], report: Report) -> list[RangeItem]:
    """Withhold every unpinned-range file of a repository where any requirements file or pyproject names an index.

    Security review P-s1: a file's own ``-i`` line (and its includes) is not the only signal; a sibling that names
    the private index means the repository's other unpinned names are private too.

    Returns:
        The range items still to check.
    """
    checked = {repo_of(root / r, root) for r in range_files}   # only repositories with ranges still to send
    private = {t for t, files in index_files.items()
               if t in checked and any(specifiers.names_index(p, repo) for p, repo in files)}
    if not private:
        return ranges
    for rel in [r for r in range_files if repo_of(root / r, root) in private]:
        path = root / rel
        index = range_files.pop(rel)[0]
        report.unscannable[index] = (rel, f"{report.unscannable[index][1]}; {REPO_INDEX_NOTE}")
        label = f"{repo_of(path, root)}: {path.relative_to(project_policy.repo_dir(path, root)).as_posix()} (private index)"
        if label not in report.withheld:
            report.withheld.append(label)
    return [it for it in ranges if it.target not in private]


def _note_ranges(report: Report, range_files: dict[str, list[int]], notes: dict[str, list[str]]) -> None:
    """Rewrite each checked manifest's unscannable reason to :data:`RANGES_NOTE` and its coverage notes."""
    for rel, (index, kept, unchecked, unreadable) in range_files.items():
        extra = list(notes.get(rel, []))
        if unchecked:
            extra.append(f"{unchecked} requirement(s) not checked (URL, VCS, editable or ===)")
        if unreadable:
            extra.append(f"{unreadable} requirement(s) not judged (specifier not read)")
        if any(e.startswith("ranges not checked") for e in extra):
            report.unscannable[index] = (rel, "; ".join([report.unscannable[index][1], *extra]))
        else:
            report.unscannable[index] = (rel, "; ".join([RANGES_NOTE.format(n=kept), *extra]))


def _runtime_findings(target: str, items: list[tuple[str, str, str, str]], report: Report) -> None:
    for kind, version, path, manager in items:
        if kind not in runtimes.PRODUCTS:
            # Reported, never dropped: a kind the server kit emits but this version cannot judge (Rule 12).
            report.unscannable.append((path, f"runtime kind {kind} not judged by this vulnscan version"))
            continue
        v = runtimes.evaluate(kind, version, path, manager)
        report.checked += 1
        if v.verdict == "unchecked":
            report.feed_errors.append(f"{target}: {kind} {version} at {path}: {v.detail}")
        elif v.verdict not in ("ok", "distro"):
            report.findings.append(Finding(kind="runtime", target=target, name=kind, version=v.version,
                                           severity=v.severity, fix=v.upgrade_to, locations=[path],
                                           detail=f"{v.verdict}: {v.detail} [{manager or 'unknown install'}]"))


#: ``ESM`` line values (anything else reads as ``unknown``).
ESM_STATES = ("enabled", "disabled", "unknown")


def _os_findings(target: str, osrel: tuple[str, str, str] | None, esm: tuple[str, str] | None,
                 managers: list[str], report: Report) -> None:
    """Judge the ``OSREL`` line (plan N5): end-of-life, Ubuntu past standard support (per ``ESM``), or fine."""
    if osrel is None:
        return   # an audit from a kit older than OSREL: nothing to judge, and not a gap of this scan
    os_id, version_id, pretty = (x.strip() for x in osrel)
    key = os_id.lower()
    if key not in runtimes.OS_PRODUCTS:
        report.unscannable.append((OS_RELEASE, f"OS {os_id or 'unknown'} not judged by this vulnscan version"))
        return
    if not version_id:
        report.unscannable.append((OS_RELEASE, f"OS {os_id} reports no VERSION_ID: its release was not judged"))
        return
    v = runtimes.evaluate_os(key, version_id)
    if v.verdict == "unchecked":
        if v.detail.startswith("release data unavailable"):
            report.feed_errors.append(f"{target}: OS {os_id} {version_id}: {v.detail}")
        else:
            report.unscannable.append((OS_RELEASE, f"OS {os_id} {version_id}: {v.detail}"))
        return
    report.checked += 1
    if v.verdict != "eol":
        return
    label = pretty or f"{os_id} {version_id}"
    extended = runtimes.os_extended_support(key, version_id) if key == "ubuntu" else False
    if extended is None:   # whether ESM still runs is unknown: never graded as covered (fail closed)
        sev, verdict = 3, "standard-support-ended"
        detail = f"OS release {label}: standard support ended; ESM state unknown (extended-support data unavailable)"
    elif extended:
        infra, apps = esm or ("unknown", "unknown")
        verdict = "standard-support-ended"
        if infra != "enabled":
            sev = 3
            detail = (f"OS release {label}: standard support ended; ESM/Pro required for security updates "
                      f"(esm-infra {infra})")
        elif apps == "enabled":
            sev, detail = 1, f"OS release {label}: standard support ended; on ESM (esm-infra and esm-apps enabled)"
        else:
            universe = sorted({m.split(":")[1] for m in managers if m.startswith("pkg:") and m.endswith(":universe")})
            sev = 2 if universe else 1
            detail = f"OS release {label}: standard support ended; on ESM (main only); universe packages need esm-apps"
            if universe:
                detail += f" (universe runtime packages without esm-apps: {', '.join(universe)})"
    else:
        sev, verdict = 3, "eol"
        detail = f"OS release {label} is end-of-life: distro security updates have stopped"
    report.findings.append(Finding(kind="host", target=target, name=OS_RELEASE, version=v.version, severity=sev,
                                   fix=v.upgrade_to, locations=["/etc/os-release"], detail=f"{verdict}: {detail}"))


#: ``SCOPE`` match modes: ``tree`` covers the path and everything under it, ``exact`` the path only.
SCOPE_MATCH = ("tree", "exact")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+!-]{0,127}$")
_REQUIRES_PYTHON: dict[tuple[str, str], str] = {}


def apply_scopes(scopes: list[tuple[str, str, str, str]], report: Report) -> None:
    """Label every finding location a ``SCOPE`` record covers; no finding is removed or regraded (Rule 12).

    Args:
        scopes: (path, label, match, evidence) records. A path that is not absolute, or is ``/``, labels nothing;
            a match other than ``tree`` covers the path only.
        report: Report whose findings get :attr:`Finding.location_labels` entries.
    """
    usable = [(p.rstrip("/"), lab, m, ev) for p, lab, m, ev in scopes if p.startswith("/") and p.rstrip("/")]
    for f in report.findings:
        for loc in f.locations:
            for path, label, match, evidence in usable:
                if loc.rstrip("/") == path or (match == "tree" and loc.startswith(path + "/")):
                    f.location_labels[loc] = {"label": label, "path": path, "evidence": evidence}
                    break


def requires_python(name: str, version: str) -> str:
    """Return the ``requires_python`` PyPI publishes for one release.

    Args:
        name: PyPI project name.
        version: Release version.

    Returns:
        The specifier text; ``""`` when the release sets none.

    Raises:
        _http.FeedError: PyPI could not be read, or the name or version is not a plain PyPI identifier.
    """
    key = (name.lower(), version)
    if key not in _REQUIRES_PYTHON:
        if not (_SAFE_NAME.fullmatch(name) and _SAFE_NAME.fullmatch(version)):
            raise _http.FeedError(f"{name[:40]!r} {version[:40]!r} is not a PyPI name and version")
        data = _http.fetch_json(f"{_http.PYPI_JSON}/{name}/{version}/json")
        info = (data or {}).get("info") if isinstance(data, dict) else None
        _REQUIRES_PYTHON[key] = str((info or {}).get("requires_python") or "").strip()
    return _REQUIRES_PYTHON[key]


def held_by_interpreter(target: str, pysites: list[tuple[str, str]], report: Report) -> None:
    """R4: report an end-of-life interpreter line whose packages cannot reach their fix (``requires_python``).

    For each non-OS ``PYSITE`` location (OS-managed paths get distro fixes, :data:`DISTRO_LOCATION`) whose line is
    end-of-life upstream, every PyPI package finding there with a fix is checked: it is held when no patch release
    of the line satisfies the fix release's ``requires_python``. One HIGH ``runtime`` finding per location lists the
    held packages; the package findings stay as they are. A ``requires_python`` PyPI does not answer, or that does
    not parse, is a feed error (never read as "not held").

    Args:
        target: Host label.
        pysites: (location, ``X.Y``) pairs from ``PYSITE`` lines.
        report: Report holding the package findings; extended in place.
    """
    for loc, line in sorted(set(pysites)):
        if DISTRO_LOCATION.fullmatch(loc) or not re.fullmatch(r"\d+\.\d+", line):
            continue
        cands = [f for f in report.findings if f.kind == "package" and f.ecosystem == "PyPI" and f.fix
                 and loc in f.locations and f.target == target]
        if not cands:
            continue
        v = runtimes.evaluate("python", f"{line}.0", loc)
        if v.verdict == "unchecked":
            report.feed_errors.append(f"{target}: python {line} at {loc}: {v.detail}")
            continue
        if v.verdict != "eol":
            continue
        probe = f"{line}.999"   # held only when no patch release of the line is allowed
        held: list[str] = []
        unread: list[str] = []
        for f in sorted(cands, key=lambda f: f.name.lower()):
            try:
                text = requires_python(f.name, f.fix)
                ok = not text or specifiers.parse_specifier(text).contains(probe)
            except (_http.FeedError, ValueError):
                unread.append(f.name)
                continue
            if not ok:
                held.append(f"{f.name} {f.version} → {f.fix} (requires_python {text})")
        if unread:
            report.feed_errors.append(f"{target}: requires_python of the fix release unread for {len(unread)} "
                                      f"package(s) at {loc}: {', '.join(unread[:5])}")
        if held:
            report.findings.append(Finding(
                kind="runtime", target=target, name="python", version=line, severity=3, fix=v.upgrade_to,
                locations=[loc],
                detail=(f"runtime-eol: python {line} is end-of-life; {len(held)} package(s) here are held below their "
                        f"fix by requires_python: {'; '.join(held)}")))


_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_COUNT = re.compile(r"^[1-9][0-9]{0,3}$")


def host_evidence(digest: str, files: str, deny: str) -> str:
    """Return one host check's evidence from its ``HOSTEVIDENCE`` line.

    Args:
        digest: The audit's sha256 over every hit file's per-host HMAC and every nginx ``deny`` rule (hex).
        files: How many files it covers.
        deny: How many deny rules it covers.

    Returns:
        ``sha256:<hex>;files=N;deny=M``, or "" when the line is malformed or covers no file or no deny rule (a known
        entry then cannot key on it).
    """
    if not (_HEX64.fullmatch(digest) and _COUNT.fullmatch(files) and _COUNT.fullmatch(deny)):
        return ""
    return f"sha256:{digest};files={files};deny={deny}"


def scan_inventory(text: str, target: str) -> Report:
    """Analyze the inventory lines a server-kit audit printed.

    Args:
        text: The audit log (line formats in this module's docstring).
        target: Host label for the report.

    Returns:
        The report: package, runtime, host (including the ``os-release`` check) and indicator findings.
    """
    report = Report(target=target)
    deps: list[tuple[str, Dep]] = []
    rts: list[tuple[str, str, str, str]] = []
    osrel: tuple[str, str, str] | None = None
    esm: tuple[str, str] | None = None
    scopes: list[tuple[str, str, str, str]] = []
    pysites: list[tuple[str, str]] = []
    distro_pkgs: list[distro_verdict.DistroPkg] = []
    updateinfo: list[distro_verdict.UpdateInfo] = []
    updateinfo_read: dict[str, str] = {}
    autoupd: dict[tuple[str, str], str] = {}
    check: Finding | None = None
    for line in text.splitlines():
        parts = line.rstrip("\r").split("\t")
        tag = parts[0]
        if len(parts) > 1 and tag not in ("HOSTCHECK", "HOSTEVIDENCE"):
            check = None   # HOSTEVIDENCE belongs to the HOSTCHECK before it: any other record (a tab) breaks the link
        if tag == "INV" and len(parts) == 5:
            _, eco, name, ver, loc = parts
            deps.append((target, Dep(eco, name, ver, "runtime", loc)))
        elif tag == "RUNTIME" and len(parts) == 5:
            rts.append((parts[1], parts[2], parts[3], parts[4]))
        elif tag == "OSREL" and len(parts) == 4:
            osrel = (parts[1], parts[2], parts[3])
        elif tag == "ESM" and len(parts) == 3:
            esm = tuple(p if p in ESM_STATES else "unknown" for p in parts[1:3])  # type: ignore[assignment]
        elif tag == "HOSTCHECK" and len(parts) == 3:
            sev = osv.SEVERITY_RANK.get(parts[1].upper(), 2)
            check = Finding(kind="host", target=target, name="host", severity=sev, detail=parts[2])
            report.findings.append(check)
        elif tag == "HOSTEVIDENCE" and len(parts) == 4 and check is not None:
            check.evidence = host_evidence(parts[1], parts[2], parts[3])
            check = None   # one evidence line per check
        elif tag == "IOC" and len(parts) == 2:
            report.findings.append(Finding(kind="ioc", target=target, name="compromise indicator",
                                           severity=4, detail=parts[1]))
        elif tag == "SCOPE" and len(parts) == 5:
            scopes.append((parts[1], parts[2], parts[3] if parts[3] in SCOPE_MATCH else "exact", parts[4]))
        elif tag == "PYSITE" and len(parts) == 3:
            pysites.append((parts[1], parts[2]))
        elif tag == "DISTROPKG" and (rec := distro_verdict.parse_distropkg(parts)) is not None:
            distro_pkgs.append(rec)
        elif tag == "UPDATEINFO" and (up := distro_verdict.parse_updateinfo(parts)) is not None:
            updateinfo.append(up)
        elif tag == "UPDATEINFOREAD" and len(parts) == 3 and parts[1] in distro_verdict.UPDATEINFO_PASSES:
            # one failed line for a pass wins over an ok one: a doubtful read gives no verdict, never "no advisory"
            updateinfo_read[parts[1]] = parts[2] if updateinfo_read.get(parts[1], "ok") == "ok" else "failed"
        elif tag == "AUTOUPD" and len(parts) == 4:
            autoupd.setdefault((parts[1], parts[2]), parts[3])
    analyze(deps, report, distro_check=True)
    _runtime_findings(target, rts, report)
    _os_findings(target, osrel, esm, [m for _k, _v, _p, m in rts], report)
    held_by_interpreter(target, pysites, report)
    distro_verdict.apply(target, osrel, esm, distro_pkgs, updateinfo, updateinfo_read, autoupd, report)
    apply_scopes(scopes, report)
    return report


#: Environment pinned for every local version probe (security review R-s1, as ``L1-audit.sh`` does on a host):
#: ``go`` never fetches a toolchain or reads the scan's ``GOFLAGS``; ``docker`` reads the local socket only.
PROBE_ENV_PIN = {"GOTOOLCHAIN": "local", "GOFLAGS": "", "DOCKER_HOST": "unix:///var/run/docker.sock"}
#: Dropped from the probe environment: it would point ``docker`` at another (possibly remote) daemon.
PROBE_ENV_DROP = ("DOCKER_CONTEXT",)


def _probe_env() -> dict[str, str]:
    """Return the probe environment: this one (PATH kept), :data:`PROBE_ENV_PIN` set, :data:`PROBE_ENV_DROP` gone."""
    env = {k: v for k, v in os.environ.items() if k not in PROBE_ENV_DROP}
    env.update(PROBE_ENV_PIN)
    return env


def _version_of(binary: str, args: list[str]) -> str:
    try:
        out = subprocess.run([binary, *args], capture_output=True, text=True, timeout=20, check=False,
                             cwd="/", env=_probe_env()).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    m = re.search(r"\d+\.\d+\.\d+", out)
    return m.group(0) if m else ""


#: Seconds one version probe may run (``docker version`` waits on the daemon socket).
PROBE_TIMEOUT = 20
#: :func:`_run_probe` problem meaning "this binary belongs to another product's probe": skip it silently.
_OTHER_PRODUCT = "other product"


def _run_probe(path: str, probe: runtimes.Probe) -> tuple[list[str], str]:
    """Run one :class:`runtimes.Probe` with ``path`` as its binary.

    Args:
        path: The binary found on PATH for ``probe.argv[0]``.
        probe: The probe: arguments, stream to read and version regex.

    Returns:
        (versions, problem): the versions read (several only for an ``each`` probe), and ``""``, or
        :data:`_OTHER_PRODUCT`, or why the version could not be judged (versions then empty).
    """
    try:
        res = subprocess.run([path, *probe.argv[1:]], capture_output=True, text=True,   # from /: no repo config
                             timeout=PROBE_TIMEOUT, check=False, cwd="/", env=_probe_env())
    except (OSError, subprocess.TimeoutExpired):
        return [], ""
    out = {"stdout": res.stdout, "stderr": res.stderr}.get(probe.stream, f"{res.stdout}\n{res.stderr}")
    if (probe.reject and probe.reject in out) or (probe.only_if and probe.only_if not in out):
        return [], _OTHER_PRODUCT
    if probe.require and probe.require not in out:
        first = out.strip().splitlines()[0][:80] if out.strip() else "no output"
        return [], f"not {probe.require} ({first}): not judged by this vulnscan version"
    found = [m.group(1) for m in re.finditer(probe.regex, out, re.M)]
    versions = list(dict.fromkeys(found if probe.each else found[:1]))
    return versions, ""


def _manager_of(path: str) -> str:
    real = os.path.realpath(path)
    if "/.nvm/" in real:
        return "nvm"
    if "/Cellar/" in real or "/linuxbrew/" in real or real.startswith("/opt/homebrew/"):
        return "brew"
    if real.startswith(("/usr/bin/", "/bin/")) and shutil.which("dpkg"):
        out = subprocess.run(["dpkg", "-S", real], capture_output=True, text=True, check=False).stdout
        if out:
            return "pkg:" + out.split(":", 1)[0]
    if real.startswith(("/usr/bin/", "/bin/")) and shutil.which("rpm"):
        out = subprocess.run(["rpm", "-qf", real], capture_output=True, text=True, check=False).stdout.strip()
        if out and "not owned" not in out:
            return "pkg:" + out
    if real.startswith(("/usr/bin/", "/System/", "/Library/Developer/")):
        return "pkg:os"
    return "tarball"


#: Target of findings about runtimes on the machine running vulnscan. Not its hostname: the agent took a
#: hostname for a server and requested server-audit on it (first live run), and the hostname would end up in
#: the ledger and reports. Server operations only ever take hosts.conf names.
LOCAL_TARGET = "this-machine"


def local_runtimes(target: str = LOCAL_TARGET) -> Report:
    """Evaluate every :data:`runtimes.PRODUCTS` probe's binary found on PATH of the machine running this.

    A binary that is not on PATH is skipped; one found but whose version cannot be read (or that is not
    the product, such as LibreSSL's ``openssl``) is unscannable. Each probe runs for at most
    :data:`PROBE_TIMEOUT` seconds; the same binary is probed once per product.

    Args:
        target: Label for the report.

    Returns:
        The report: runtime findings, and a runtime whose version cannot be read as unscannable.
    """
    report = Report(target=target)
    items: list[tuple[str, str, str, str]] = []
    seen: set[tuple[str, str]] = set()
    for kind, product in runtimes.PRODUCTS.items():
        for probe in product.probes:
            path = shutil.which(probe.argv[0])
            if not path or (kind, os.path.realpath(path)) in seen:
                continue
            seen.add((kind, os.path.realpath(path)))
            versions, problem = _run_probe(path, probe)
            if problem == _OTHER_PRODUCT:
                continue
            if not versions:
                report.unscannable.append((path, problem or f"could not read the {kind} version"))
                continue
            manager = _manager_of(path)
            items += [(kind, ver, path, manager) for ver in versions]
    _runtime_findings(target, items, report)
    return report
