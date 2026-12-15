"""Active-exploitation intelligence: CISA KEV catalog and FIRST EPSS scores.

Enriches findings with two live, stdlib-only feeds:

- **CISA KEV** (:data:`KEV_URL`): known actively exploited CVEs. Any finding whose advisory IDs
  (or OSV ``aliases`` / ``upstream``) include a KEV CVE gets ``finding.kev = True`` and is
  escalated to ``CRITICAL`` (rank 4), ensuring it never slips below ``--fail-on high`` and
  immediately voids any signed ``known`` waiver (:mod:`.known_report`).
- **FIRST EPSS** (:data:`EPSS_URL`): 30-day exploitation probability (0.0–1.0) per CVE, batched
  in chunks of :data:`EPSS_BATCH`. Populates ``finding.epss`` with the highest probability across
  the finding's CVEs.

Both feeds fail closed: a fetch or parse error appends to ``report.feed_errors`` (exit 3) so a
feed outage is never mistaken for "not actively exploited".
"""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Iterable

from agentteams.vulnscan import _http, osv
from agentteams.vulnscan.report import Finding, Report

KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
EPSS_URL = "https://api.first.org/data/v1/epss"
EPSS_BATCH = 100
#: EPSS probability threshold at or above which the score is noted in ``finding.detail``.
EPSS_NOTE_THRESHOLD = 0.10

_CVE = re.compile(r"^CVE-\d{4}-\d{4,}$")
_KEV_CACHE: dict[str, frozenset[str]] = {}
_EPSS_CACHE: dict[str, tuple[float, float]] = {}


def clear_cache() -> None:
    """Drop cached KEV and EPSS responses (used by tests)."""
    _KEV_CACHE.clear()
    _EPSS_CACHE.clear()


def fetch_kev() -> frozenset[str]:
    """Return the set of CVE IDs listed in the CISA KEV catalog (cached per process).

    Raises:
        _http.FeedError: The catalog could not be fetched or had an unexpected JSON structure.
    """
    if "kev" not in _KEV_CACHE:
        data = _http.fetch_json(KEV_URL)
        vulns = data.get("vulnerabilities") if isinstance(data, dict) else None
        if not isinstance(vulns, list):
            raise _http.FeedError("CISA KEV: malformed catalog (missing vulnerabilities list)")
        cves = {
            cid.upper()
            for entry in vulns
            if isinstance(entry, dict)
            and isinstance((cid := entry.get("cveID")), str)
            and _CVE.fullmatch(cid.strip().upper())
        }
        _KEV_CACHE["kev"] = frozenset(cves)
    return _KEV_CACHE["kev"]


def _parse_epss_row(row: object) -> tuple[str, float, float] | None:
    if not isinstance(row, dict):
        return None
    cid = str(row.get("cve") or "").strip().upper()
    if not _CVE.fullmatch(cid):
        return None
    try:
        score = float(row["epss"])
        pct = float(row.get("percentile", 0.0))
    except (KeyError, TypeError, ValueError):
        return None
    if 0.0 <= score <= 1.0 and 0.0 <= pct <= 1.0:
        return cid, score, pct
    return None


def fetch_epss(cves: Iterable[str]) -> dict[str, tuple[float, float]]:
    """Return ``{cve: (epss_probability, percentile)}`` from FIRST EPSS (cached per CVE).

    Args:
        cves: CVE identifiers to query.

    Returns:
        Mapping for CVEs returned by FIRST EPSS; CVEs without a score are absent.

    Raises:
        _http.FeedError: The EPSS API could not be fetched or returned a malformed response.
    """
    wanted = sorted({c.strip().upper() for c in cves if isinstance(c, str) and _CVE.fullmatch(c.strip().upper())})
    missing = [c for c in wanted if c not in _EPSS_CACHE]
    for start in range(0, len(missing), EPSS_BATCH):
        chunk = missing[start:start + EPSS_BATCH]
        query = urllib.parse.urlencode({"cve": ",".join(chunk)})
        data = _http.fetch_json(f"{EPSS_URL}?{query}")
        rows = data.get("data") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise _http.FeedError("FIRST EPSS: malformed reply (missing data list)")
        for row in rows:
            parsed = _parse_epss_row(row)
            if parsed is not None:
                _EPSS_CACHE[parsed[0]] = (parsed[1], parsed[2])
    return {c: _EPSS_CACHE[c] for c in wanted if c in _EPSS_CACHE}


def cves_for_finding(finding: Finding, report: Report) -> list[str]:
    """Return all CVE IDs associated with ``finding`` (direct IDs plus OSV aliases/upstream).

    An OSV detail lookup failure is recorded in ``report.feed_errors`` (fail closed).
    """
    found: set[str] = set()
    for vid in finding.ids:
        up = vid.strip().upper()
        if _CVE.fullmatch(up):
            found.add(up)
            continue
        try:
            rec = osv.details(vid)
        except _http.FeedError as exc:
            report.feed_errors.append(f"KEV CVE alias lookup failed for {vid}: {exc}")
            continue
        if not isinstance(rec, dict):
            continue
        for field in ("aliases", "upstream"):
            vals = rec.get(field)
            if isinstance(vals, list):
                for v in vals:
                    if isinstance(v, str) and _CVE.fullmatch(v.strip().upper()):
                        found.add(v.strip().upper())
    return sorted(found)


def _append_detail(finding: Finding, note: str) -> None:
    if note in finding.detail:
        return
    finding.detail = f"{finding.detail}; {note}" if finding.detail else note


def enrich_report(report: Report, *, check_kev: bool = True, check_epss: bool = False) -> None:
    """Enrich ``report.findings`` in place with CISA KEV and optional FIRST EPSS signals.

    Args:
        report: Report whose findings with advisory IDs are enriched.
        check_kev: Check CVEs against CISA KEV; matching findings get ``kev=True`` and severity 4.
        check_epss: Fetch FIRST EPSS scores and store the highest probability on ``finding.epss``.
    """
    if not check_kev and not check_epss:
        return
    with_ids = [f for f in report.findings if f.ids]
    if not with_ids:
        return

    cve_map: dict[int, list[str]] = {idx: cves_for_finding(f, report) for idx, f in enumerate(with_ids)}
    all_cves = sorted({c for cs in cve_map.values() for c in cs})
    if not all_cves:
        return

    if check_kev:
        try:
            catalog = fetch_kev()
        except _http.FeedError as exc:
            report.feed_errors.append(f"CISA KEV feed unavailable: {exc}")
        else:
            for idx, f in enumerate(with_ids):
                hits = [c for c in cve_map[idx] if c in catalog]
                if hits:
                    f.kev = True
                    f.severity = max(f.severity, 4)
                    _append_detail(f, f"CISA KEV actively exploited ({', '.join(hits[:3])})")

    if check_epss:
        try:
            scores = fetch_epss(all_cves)
        except _http.FeedError as exc:
            report.feed_errors.append(f"FIRST EPSS feed unavailable: {exc}")
        else:
            for idx, f in enumerate(with_ids):
                matched = [scores[c][0] for c in cve_map[idx] if c in scores]
                if matched:
                    best = round(max(matched), 4)
                    f.epss = best
                    if best >= EPSS_NOTE_THRESHOLD:
                        _append_detail(f, f"EPSS {best:.1%}")
