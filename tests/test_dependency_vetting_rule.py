"""Regression tests: Rule S-10 (Dependency Vetting Before Install) exists inside the security
template's Invariant Core fence, its verdict row and cross-references are wired up, and the
prevention playbook carries the matching baseline lines.

See tmp/by-week/2026-W33/npm-release-cooldown-security-default.plan.md. The release cooldown was
deprecated on 2026-10-26 and restored on 2026-10-29 (operator ruling), together with a latest-stable-only
rule and a carve-out: neither ever blocks remediating a vulnerability the vulnerability scan detected
(tmp/by-week/2026-W44/s10-cooldown-latest-stable-carveout.plan.md). The operator ruling of 2026-12-02 widened
the carve-out to any update required to handle a security vulnerability: one the scan reports, or a published
advisory (CVE/GHSA/OSV) affecting the installed release, recorded with its id, source URL and affected range.
"""
from __future__ import annotations

import json
from pathlib import Path

import agentteams
from agentteams import security_refs
from agentteams.security_feed_render import _format_prevention_playbook
from agentteams.security_refs import _STATIC_SOURCE_ENTRIES, _merge_static_sources

_TEMPLATE = (
    Path(agentteams.__file__).parent
    / "templates"
    / "universal"
    / "security.template.md"
)


def _template_text() -> str:
    return _TEMPLATE.read_text(encoding="utf-8")


def _fence() -> tuple[str, int, int]:
    text = _template_text()
    begin = text.index("<!-- AGENTTEAMS:BEGIN security_rules_invariant")
    end = text.index("<!-- AGENTTEAMS:END security_rules_invariant")
    return text, begin, end


def test_rule_s10_exists_inside_the_invariant_fence():
    text, begin, end = _fence()
    rule_pos = text.index("**Rule S-10: Dependency Vetting Before Install**")
    assert begin < rule_pos < end


def _s10_body() -> str:
    text = _template_text()
    rule_start = text.index("**Rule S-10: Dependency Vetting Before Install**")
    next_section = text.index("### HALT vs. CONDITIONAL PASS Escalation Criteria")
    return text[rule_start:next_section].replace("\n  ", " ")


def test_rule_s10_names_the_vetting_sources_and_cooldown():
    text = _template_text()
    rule_start = text.index("**Rule S-10: Dependency Vetting Before Install**")
    next_section = text.index("### HALT vs. CONDITIONAL PASS Escalation Criteria")
    detail = (_TEMPLATE.parent / "security-rules-detail.reference.template.md").read_text(encoding="utf-8")
    # The source list and URLs are rule detail, read through the body's read line.
    body = text[rule_start:next_section] + detail[detail.index("## Rule S-10"):detail.index("## Rule S-VM")]
    assert "§ Rule S-10 of" in text[rule_start:next_section]
    for marker in (
        "https://security.snyk.io/",
        "https://docs.npmjs.com/auditing-package-dependencies-for-security-vulnerabilities",
        "OSV.dev",
        "`npm audit`",
        "default 14 days",
    ):
        assert marker in body, f"Rule S-10 is missing {marker!r}"


def test_rule_s10_never_delays_remediation():
    """Remediating a security vulnerability is never delayed (KEV patch urgency)."""
    flat = " ".join(_s10_body().split())
    assert ("Remediating a security vulnerability (scan-reported, or a published advisory (CVE/GHSA/OSV) affecting "
            "the installed release) is never delayed by this rule") in flat


def test_rule_s10_requires_the_latest_stable_release():
    body = _s10_body()
    assert "**Latest stable release only:**" in body
    for marker in ("pre-release", "yanked or deprecated release", "an older release when a newer stable"):
        assert marker in body, f"the latest-stable rule is missing {marker!r}"


def test_security_remediation_carve_out_lifts_both_rules_and_only_those():
    """The carve-out (operator ruling 2026-12-02) exempts the fix for a security vulnerability, scan-reported or a
    published advisory affecting the installed release, from the cooldown and the latest-stable rule, never from the
    vulnerability search or S-9 identity; it covers only the affected packages and the advisory id is recorded."""
    body = _s10_body()
    start = body.index("**Security-vulnerability remediation carve-out")
    carve = body[start: body.index("- ⚠️ **First-party toolchain group", start)]
    flat = " ".join(carve.split())
    assert "never block an update required to handle a security vulnerability" in flat
    assert "unless an update is required to handle a security vulnerability" in flat
    assert "the project's vulnerability scan (`python -m agentteams.vulnscan`, Rule S-VM) reports" in flat
    assert "a published advisory (CVE/GHSA/OSV) that affects the installed or pinned release" in flat
    assert "may be adopted inside the cooldown window" in flat and "need not be the latest stable release" in flat
    assert "the scan finding is its record" in flat
    assert "`@security` clearance or decisions-log row must name the advisory id" in flat
    assert "must still pass the vulnerability search" in flat and "Rule S-9" in flat
    assert "covers only the affected packages" in flat
    assert "Anything else installed or updated in the same change stays under both rules" in flat
    assert "(outside the remediation and toolchain-group carve-outs) the cooldown or the latest-stable rule" in body


def _carve_out_text() -> str:
    body = _s10_body()
    start = body.index("**Security-vulnerability remediation carve-out")
    return " ".join(body[start: body.index("- ⚠️ **First-party toolchain group", start)].split())


def test_carve_out_applies_only_when_no_fixed_release_has_cleared_the_cooldown():
    """Condition 1 (review of #693): the ruling lifts the cooldown only when the update is *required*, so an
    advisory never justifies a newer release inside the window when a fixed release has already cleared it."""
    carve = _carve_out_text()
    assert ("An update is required inside the window only when no release that fixes the advisory has cleared "
            "the cooldown") in carve
    assert "already has a fixed release older than the cooldown, adopt that one" in carve
    assert "Citing an advisory never justifies a newer release inside the window" in carve
    assert "need not be the latest stable release" in carve


def test_a_published_advisory_must_be_recorded_with_id_source_and_range():
    """Condition 2 (review of #693): an advisory the scan does not report is recorded with its id, source URL and
    the affected range covering the installed version; a withdrawn or rejected advisory does not qualify. A
    scan-reported vulnerability keeps the no-extra-review path."""
    carve = _carve_out_text()
    assert ("must name the advisory id, its source URL and the affected version range that covers the installed or "
            "pinned version") in carve
    assert "a withdrawn or rejected advisory does not qualify" in carve
    assert "A vulnerability the scan reports needs no exception, exemption or extra review" in carve


def test_local_repository_carve_out_lifts_the_cooldown_only():
    """The first-party toolchain group (v1.1.2) exempts its repositories from the cooldown and from a
    per-release pin row, never from the vulnerability search, S-9 identity or the latest-stable rule."""
    body = _s10_body()
    start = body.index("**First-party toolchain group")
    carve = body[start: body.index("- ✅ Pin exact versions", start)]
    assert "{S10_TOOLCHAIN_GROUP}" in carve and "A brief edit alone exempts nothing in a governed workspace" in carve
    assert "Nothing else is lifted" in carve and "still pass the vulnerability search" in carve
    assert "Rule S-9" in carve and "--verify-toolchain-pin" in carve and "fails closed" in carve
    assert "no per-release operator decision row" in carve and "own `@security`" in carve
    assert "latest-stable rule still applies" in carve and "release candidate still needs a recorded" in carve
    assert "Every other repository and package stays under the cooldown" in carve


def test_verdict_table_has_a_rule_s10_row():
    text, begin, end = _fence()
    row_pos = text.index("younger than the Rule S-10 cooldown")
    assert begin < row_pos < end
    row_line = text[text.rfind("\n", 0, row_pos): text.index("\n", row_pos)]
    assert "CONDITIONAL PASS" in row_line
    assert "not the latest stable release" in row_line
    assert "remediates a vulnerability the scan detected or a published advisory (CVE/GHSA/OSV)" in row_line
    assert "its id, source URL and affected range recorded" in row_line


def test_rule_s10_is_cross_referenced_not_restated():
    text = _template_text()
    s9_start = text.index("**Rule S-9: Pathway Safety Verification**")
    s10_start = text.index("**Rule S-10: Dependency Vetting Before Install**")
    assert "Rule S-10" in text[s9_start:s10_start], "S-9 checklist must cross-reference S-10"
    detail = (_TEMPLATE.parent / "security-rules-detail.reference.template.md").read_text(encoding="utf-8")
    slop = detail.index("**Supply-chain / slopsquatting**")
    assert "Rule S-10" in detail[slop: detail.index("\n", slop)], (
        "the slopsquatting bullet must cross-reference S-10"
    )


def test_playbook_carries_dependency_vetting_baseline_lines():
    playbook = _format_prevention_playbook([])
    assert "Before any package/module install" in playbook
    assert "package-release cooldown (default 14 days)" in playbook
    assert "latest stable release" in playbook
    assert "ever blocks an update required to handle a security vulnerability" in playbook
    assert "published advisory (CVE/GHSA/OSV) affecting the installed release, with its id recorded" in playbook
    assert "inside the cooldown only when no release that fixes it has cleared the cooldown" in playbook
    deprecated = _format_prevention_playbook([], cooldown_deprecated=True)
    assert "inside the cooldown only when" not in deprecated and "The latest-stable rule never blocks" in deprecated


def test_static_source_entries_include_snyk_and_npm_audit():
    names = {entry["name"] for entry in _STATIC_SOURCE_ENTRIES}
    assert "Snyk Vulnerability DB" in names
    assert "npm audit docs" in names


def test_stale_cache_fallback_restores_static_sources(monkeypatch, tmp_path: Path) -> None:
    """The stale-cache path (online fetch fails, cache exists) replaces the whole sources
    list with the cached one. A cache written by a pre-S-10 module version carries the old
    8-entry list — the merge must restore the Snyk/npm entries without disturbing the
    positional slots the fetch code updates by index (sources[0]/[2]/[3]/[4])."""
    output_dir = tmp_path / ".github" / "agents"
    ref_dir = output_dir / "references"
    ref_dir.mkdir(parents=True, exist_ok=True)

    pre_s10_sources = [
        {"name": "CISA KEV", "url": "https://example.test/kev", "status": "ok"},
        {"name": "MITRE CVE", "url": "https://example.test/cve", "status": "metadata_only"},
        {"name": "FIRST EPSS", "url": "https://example.test/epss", "status": "ok"},
        {"name": "NVD (NIST)", "url": "https://example.test/nvd", "status": "ok"},
        {"name": "OSV.dev", "url": "https://example.test/osv", "status": "ok"},
        {"name": "OWASP LLM Top 10", "url": "https://example.test/owasp", "status": "static"},
        {"name": "MITRE ATLAS", "url": "https://example.test/atlas", "status": "static"},
        {"name": "MITRE CWE", "url": "https://example.test/cwe", "status": "static"},
    ]
    cache_payload = {
        "generated_at": "2026-08-01T00:00:00Z",
        "sources": pre_s10_sources,
        "vulnerabilities": [
            {
                "cve": "CVE-2026-2222",
                "vendor": "StaleVendor",
                "product": "StaleProduct",
                "name": "Stale Vulnerability",
                "date_added": "2026-07-30",
                "required_action": "Patch it.",
                "known_ransomware_campaign_use": "Unknown",
            }
        ],
    }
    (ref_dir / "security-vulnerability-watch.json").write_text(
        json.dumps(cache_payload), encoding="utf-8",
    )

    def _fail_urlopen(*args, **kwargs):
        raise OSError("network down")

    monkeypatch.setattr(security_refs.urllib.request, "urlopen", _fail_urlopen)

    placeholders = security_refs.build_security_placeholders(
        output_dir=output_dir,
        offline=False,
        max_items=5,
    )

    registry = placeholders["SECURITY_SOURCE_REGISTRY"]
    assert "CVE-2026-2222" in placeholders["SECURITY_CURRENT_THREATS_SUMMARY"]
    assert "Snyk Vulnerability DB" in registry
    assert "npm audit docs" in registry
    # Slot integrity: the cached positional entries are intact and not overwritten.
    assert "CISA KEV" in registry
    assert "OSV.dev" in registry


def test_merge_static_sources_restores_missing_entries_without_duplicating():
    restored = _merge_static_sources(
        [{"name": "CISA KEV", "url": "https://example.test", "status": "cached"}]
    )
    names = [s["name"] for s in restored]
    assert names.count("Snyk Vulnerability DB") == 1
    assert names.count("npm audit docs") == 1
    # Idempotent: a second merge adds nothing.
    assert len(_merge_static_sources(restored)) == len(restored)


def test_cooldown_is_unconditional_across_ecosystems():
    """The cooldown applies to every update/installation in every ecosystem — a future edit must not
    quietly re-narrow it to npm (generalized 2026-08-17; restored 2026-10-29 by operator ruling)."""
    flat = _s10_body()
    assert "wait before installing" in flat
    assert "all ecosystems" in flat
    assert "cooldown is deprecated" not in flat
    # Distro-curated security updates of installed packages are remediation, not adoption.
    assert "remediation, not adoption" in flat
    assert "Never install a release that fails the vulnerability search" in flat
    assert "not only npm" in _format_prevention_playbook([])
