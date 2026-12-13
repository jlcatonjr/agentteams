"""Tests for vulnscan completeness enhancements: CISA KEV, FIRST EPSS, GitHub Actions,
Go stdlib, PyPI yanked checks, and hardened L1-audit.sh host checks.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from agentteams.vulnscan import _http, actions, engine, kev, lockfiles, manifests, osv, runtimes
from agentteams.vulnscan.report import EXIT_CLEAN, EXIT_COMPROMISE, EXIT_FINDINGS, EXIT_UNSCANNED, Finding, Report

L1_SCRIPT = Path(__file__).resolve().parents[1] / "agentteams" / "data" / "server_kit" / "L1-audit.sh"


def _adv(vid: str, eco: str, name: str, introduced: str, fixed: str | None, severity: str = "HIGH",
         aliases: list[str] | None = None) -> dict:
    events = [{"introduced": introduced}] + ([{"fixed": fixed}] if fixed else [])
    rec: dict = {
        "id": vid,
        "database_specific": {"severity": severity} if severity else {},
        "affected": [{"package": {"ecosystem": eco, "name": name}, "ranges": [{"type": "ECOSYSTEM", "events": events}]}],
    }
    if aliases:
        rec["aliases"] = aliases
    return rec


@pytest.fixture(autouse=True)
def _reset_caches() -> None:
    osv._DETAILS.clear()
    osv._PYPI_YANKED.clear()
    runtimes._CACHE.clear()
    kev.clear_cache()


# ---------------------------------------------------------------- CISA KEV & FIRST EPSS

def test_http_allowlists_kev_and_epss_hosts() -> None:
    assert "www.cisa.gov" in _http.ALLOWED_HOSTS
    assert "api.first.org" in _http.ALLOWED_HOSTS
    assert "www.cisa.gov" in _http.SIZE_BOUNDS
    assert "api.first.org" in _http.SIZE_BOUNDS


def test_kev_escalates_moderate_alias_and_forces_exit_findings(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_fetch(url: str, payload: dict | None = None, **_: object) -> object:
        if url.endswith("/v1/vulns/GHSA-1111-2222-3333"):
            return _adv("GHSA-1111-2222-3333", "PyPI", "demo", "0", "2.0.0", "MODERATE",
                        aliases=["CVE-2026-12345"])
        if url == kev.KEV_URL:
            return {"vulnerabilities": [{"cveID": "CVE-2026-12345"}]}
        if url.startswith(kev.EPSS_URL):
            return {"data": [{"cve": "CVE-2026-12345", "epss": "0.8421", "percentile": "0.99"}]}
        raise _http.FeedError(f"unexpected URL {url}")

    monkeypatch.setattr(_http, "fetch_json", fake_fetch)
    f = Finding(kind="package", target="app", name="demo", version="1.0.0", ecosystem="PyPI",
                scope="dev", severity=2, rated=2, ids=["GHSA-1111-2222-3333"])
    rep = Report(target="app", findings=[f])
    assert rep.exit_code("high", include_dev=False) == EXIT_CLEAN

    kev.enrich_report(rep, check_kev=True, check_epss=True)
    assert f.kev is True
    assert f.severity == 4
    assert f.epss == pytest.approx(0.8421)
    assert "CISA KEV" in f.detail
    assert "EPSS 84.2%" in f.detail
    assert rep.exit_code("high", include_dev=False) == EXIT_FINDINGS


def test_kev_feed_failure_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_fetch(url: str, payload: dict | None = None, **_: object) -> object:
        raise _http.FeedError("cisa unreachable")

    monkeypatch.setattr(_http, "fetch_json", fake_fetch)
    f = Finding(kind="package", target="app", name="demo", version="1.0.0", ecosystem="PyPI",
                severity=2, ids=["CVE-2026-99999"])
    rep = Report(target="app", findings=[f])
    kev.enrich_report(rep, check_kev=True)
    assert rep.feed_errors and "CISA KEV" in rep.feed_errors[0]
    assert rep.exit_code("high") == EXIT_UNSCANNED


# ---------------------------------------------------------------- GitHub Actions

def test_actions_refs_and_scan_workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    wf_dir = tmp_path / "repo" / ".github" / "workflows"
    wf_dir.mkdir(parents=True)
    sha = "a" * 40
    wf = wf_dir / "ci.yml"
    wf.write_text(
        "name: CI\n"
        "jobs:\n"
        "  build:\n"
        "    steps:\n"
        "      - uses: actions/checkout@v4\n"
        f"      - uses: actions/setup-python@{sha}  # pinned\n"
        "      - uses: ./local-action\n"
        "      - uses: docker://alpine:3.20\n"
        "      - uses: evil/action@v1.0.0\n"
        "      - uses: ${{ inputs.action }}\n",
        encoding="utf-8",
    )

    discovered = manifests.discover(tmp_path)
    assert wf in discovered

    found_refs, notes = actions.refs(wf)
    assert [(r.repo, r.ref, r.pinned_sha) for r in found_refs] == [
        ("actions/checkout", "v4", False),
        ("actions/setup-python", sha, True),
        ("evil/action", "v1.0.0", False),
    ]
    assert any("expression" in n for n in notes)

    def fake_fetch(url: str, payload: dict | None = None, **_: object) -> object:
        if url.endswith("/querybatch"):
            out = []
            for q in payload["queries"]:
                pkg = (q["package"]["ecosystem"], q["package"]["name"], q["version"])
                if pkg == ("GitHub Actions", "evil/action", "1.0.0"):
                    out.append({"vulns": [{"id": "MAL-2026-0001"}]})
                else:
                    out.append({})
            return {"results": out}
        if url.endswith("/v1/vulns/MAL-2026-0001"):
            return _adv("MAL-2026-0001", "GitHub Actions", "evil/action", "0", None, "CRITICAL")
        raise _http.FeedError(f"unexpected URL {url}")

    monkeypatch.setattr(_http, "fetch_json", fake_fetch)
    rep = engine.scan_path(tmp_path)
    action_findings = [f for f in rep.findings if f.kind == "action"]
    assert {f.name for f in action_findings} == {"actions/checkout", "evil/action"}
    assert all(f.severity == 1 for f in action_findings)
    mal_findings = [f for f in rep.findings if f.malicious]
    assert len(mal_findings) == 1 and mal_findings[0].name == "evil/action"
    assert rep.exit_code("high") == EXIT_COMPROMISE


# ---------------------------------------------------------------- Go stdlib & PyPI yanked

def test_go_mod_emits_stdlib_when_three_part_version_or_toolchain_present(tmp_path: Path) -> None:
    mod_patch = tmp_path / "a" / "go.mod"
    mod_patch.parent.mkdir()
    mod_patch.write_text("module example.com/a\n\ngo 1.22.3\n\nrequire a.example/b v1.0.0\n", encoding="utf-8")
    r1 = lockfiles.read_go_mod(mod_patch)
    assert ("Go", "stdlib", "1.22.3", "runtime") in r1.deps
    assert lockfiles.GO_STDLIB_NOTE not in r1.notes

    mod_tc = tmp_path / "b" / "go.mod"
    mod_tc.parent.mkdir()
    mod_tc.write_text("module example.com/b\n\ngo 1.22\ntoolchain go1.22.7\n\nrequire a.example/b v1.0.0\n",
                      encoding="utf-8")
    r2 = lockfiles.read_go_mod(mod_tc)
    assert ("Go", "stdlib", "1.22.7", "runtime") in r2.deps
    assert lockfiles.GO_STDLIB_NOTE not in r2.notes


def test_go_stdlib_advisories(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_fetch(url: str, payload: dict | None = None, **_: object) -> object:
        assert url.endswith("/querybatch")
        q = payload["queries"][0]
        assert q == {"package": {"ecosystem": "Go", "name": "stdlib"}, "version": "1.22.3"}
        return {"results": [{"vulns": [{"id": "GO-2026-0001"}]}]}

    monkeypatch.setattr(_http, "fetch_json", fake_fetch)
    assert runtimes.go_stdlib_advisories("go1.22.3") == ["GO-2026-0001"]


def test_pypi_yanked_returns_reason_or_none(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_fetch(url: str, payload: dict | None = None, **_: object) -> object:
        if url.endswith("/badpkg/1.0.0/json"):
            return {"info": {"yanked": True, "yanked_reason": "compromised wheel"}}
        if url.endswith("/okpkg/2.0.0/json"):
            return {"info": {"yanked": False, "yanked_reason": None}}
        raise _http.FeedError(f"unexpected URL {url}")

    monkeypatch.setattr(_http, "fetch_json", fake_fetch)
    assert osv.pypi_yanked("badpkg", "1.0.0") == "compromised wheel"
    assert osv.pypi_yanked("okpkg", "2.0.0") is None


# ---------------------------------------------------------------- L1-audit.sh hardened host checks

def _run_l1_fn(fn_call: str, l1_root: Path, extra_path: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": (f"{extra_path}:" if extra_path else "") + "/usr/bin:/bin:/opt/homebrew/bin",
        "AGENTTEAMS_L1_ROOT": str(l1_root),
    }
    # Source L1-audit.sh without running main by stripping the final `main < /dev/null` line.
    body = L1_SCRIPT.read_text(encoding="utf-8").rsplit("main < /dev/null", 1)[0]
    script = f"{body}\n{fn_call}\n"
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env, timeout=15, check=False)


def test_l1_ssh_hardening_and_persistence_checks(tmp_path: Path) -> None:
    (tmp_path / "etc" / "ssh").mkdir(parents=True)
    (tmp_path / "etc" / "ssh" / "sshd_config").write_text(
        "# comment\nPermitRootLogin yes\nPasswordAuthentication yes\n", encoding="utf-8"
    )
    res_ssh = _run_l1_fn("ssh_section", tmp_path)
    assert res_ssh.returncode == 0
    assert "HOSTCHECK\tHIGH\tsshd_config enables PermitRootLogin yes" in res_ssh.stdout
    assert "HOSTCHECK\tMODERATE\tsshd_config enables PasswordAuthentication yes" in res_ssh.stdout

    # Persistence: /etc/ld.so.preload + suspicious executable .pth
    (tmp_path / "etc" / "ld.so.preload").write_text("/tmp/evil.so\n", encoding="utf-8")
    sp = tmp_path / "usr" / "lib" / "python3.12" / "site-packages"
    sp.mkdir(parents=True)
    (sp / "evil.pth").write_text("import os, base64; exec(base64.b64decode('eA=='))\n", encoding="utf-8")
    (sp / "benign.pth").write_text("/opt/app/src\n", encoding="utf-8")
    res_ioc = _run_l1_fn("DEEP=false; ioc_section", tmp_path)
    assert "HOSTCHECK\tHIGH\tnon-empty /etc/ld.so.preload present" in res_ioc.stdout
    assert "HOSTCHECK\tHIGH\texecutable .pth file with suspicious primitives:" in res_ioc.stdout
    assert "benign.pth" not in res_ioc.stdout


def test_l1_stale_dnf_metadata_escalates_high(tmp_path: Path) -> None:
    repodata = tmp_path / "var" / "cache" / "dnf" / "base" / "repodata"
    repodata.mkdir(parents=True)
    repomd = repodata / "repomd.xml"
    repomd.write_text("<repomd/>\n", encoding="utf-8")
    old_time = time.time() - (80 * 3600)
    os.utime(repomd, (old_time, old_time))

    res = _run_l1_fn("dnf_autoupd", tmp_path)
    assert "HOSTCHECK\tHIGH\tdnf metadata is" in res.stdout


def test_l1_wildcard_internal_listeners_flagged(tmp_path: Path) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    ss_stub = fake_bin / "ss"
    ss_stub.write_text(
        "#!/usr/bin/env bash\n"
        "cat <<'EOF'\n"
        "LISTEN 0 511 0.0.0.0:6379 0.0.0.0:* users:((\"redis-server\",pid=1,fd=6))\n"
        "LISTEN 0 128 127.0.0.1:5432 0.0.0.0:* users:((\"postgres\",pid=2,fd=5))\n"
        "LISTEN 0 128 [::]:2375 [::]:* users:((\"dockerd\",pid=3,fd=4))\n"
        "EOF\n",
        encoding="utf-8",
    )
    ss_stub.chmod(0o755)
    res = _run_l1_fn("services_section", tmp_path, extra_path=fake_bin)
    assert "HOSTCHECK\tHIGH\tRedis port 6379 listening on wildcard 0.0.0.0:6379" in res.stdout
    assert "HOSTCHECK\tCRITICAL\tunencrypted Docker daemon TCP port 2375 listening on wildcard [::]:2375" in res.stdout
    assert "5432" not in "\n".join(ln for ln in res.stdout.splitlines() if ln.startswith("HOSTCHECK"))
