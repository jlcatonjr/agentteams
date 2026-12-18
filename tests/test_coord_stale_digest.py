"""Tests for agentteams._coord_stale_digest and coord_dashboard /api/stale-digest integration."""

from __future__ import annotations

import http.client
import json
import threading
from pathlib import Path

from agentteams import _coord_stale_digest, coord_dashboard

EMPTY_DIGEST = {
    "generated_at": 0.0,
    "teams_scanned": 0,
    "retired_count": 0,
    "retired_threads": [],
    "archived_conversations": [],
    "stalled_count": 0,
    "stalled_items": [],
}


def test_exports_and_filename_constant() -> None:
    assert _coord_stale_digest.STALE_DIGEST_FILENAME == ".stale-digest.json"
    assert set(_coord_stale_digest.__all__) == {
        "STALE_DIGEST_FILENAME",
        "read_stale_digest",
        "render_stale_digest_markdown",
    }


def test_read_stale_digest_missing_returns_empty(tmp_path: Path) -> None:
    assert _coord_stale_digest.read_stale_digest(tmp_path) == EMPTY_DIGEST


def test_read_stale_digest_valid_payload(tmp_path: Path) -> None:
    payload = {
        "generated_at": 1734360000.5,
        "teams_scanned": 7,
        "retired_count": 2,
        "retired_threads": [{"team": "portal", "thread_key": "thr-1"}, "thr-2"],
        "archived_conversations": ["conv-1"],
        "stalled_count": 1,
        "stalled_items": [
            {
                "severity": "high",
                "team": "agentteams",
                "kind": "worktree",
                "anchor": "feat/stale-triage",
                "age_seconds": 14400,
            }
        ],
    }
    (tmp_path / _coord_stale_digest.STALE_DIGEST_FILENAME).write_text(
        json.dumps(payload), encoding="utf-8"
    )
    assert _coord_stale_digest.read_stale_digest(tmp_path) == payload


def test_read_stale_digest_rejects_symlink(tmp_path: Path) -> None:
    real_file = tmp_path / "real.json"
    real_file.write_text(json.dumps({"teams_scanned": 5, "stalled_count": 2}), encoding="utf-8")
    link = tmp_path / _coord_stale_digest.STALE_DIGEST_FILENAME
    link.symlink_to(real_file)
    assert _coord_stale_digest.read_stale_digest(tmp_path) == EMPTY_DIGEST


def test_read_stale_digest_rejects_oversized_file(tmp_path: Path) -> None:
    path = tmp_path / _coord_stale_digest.STALE_DIGEST_FILENAME
    oversized = json.dumps({"teams_scanned": 3, "pad": "x" * (256 * 1024 + 64)})
    path.write_text(oversized, encoding="utf-8")
    assert _coord_stale_digest.read_stale_digest(tmp_path) == EMPTY_DIGEST


def test_read_stale_digest_rejects_invalid_json_and_non_dict_and_dir(tmp_path: Path) -> None:
    path = tmp_path / _coord_stale_digest.STALE_DIGEST_FILENAME
    path.write_text("{not valid json", encoding="utf-8")
    assert _coord_stale_digest.read_stale_digest(tmp_path) == EMPTY_DIGEST

    path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    assert _coord_stale_digest.read_stale_digest(tmp_path) == EMPTY_DIGEST

    path.unlink()
    path.mkdir()
    assert _coord_stale_digest.read_stale_digest(tmp_path) == EMPTY_DIGEST


def test_render_stale_digest_markdown_empty() -> None:
    md = _coord_stale_digest.render_stale_digest_markdown(EMPTY_DIGEST)
    assert "# Stale-Work Digest" in md
    assert "**Teams scanned:** 0" in md
    assert "**Stalled items:** 0" in md
    assert "**Auto-retired threads:** 0" in md
    assert "No genuinely stalled work items detected." in md
    assert "## Auto-Retired Threads" not in md


def test_render_stale_digest_markdown_ranked_opsec_and_retired() -> None:
    home = str(Path.home())
    digest = {
        "generated_at": 1734360000.0,
        "teams_scanned": 9,
        "retired_count": 2,
        "retired_threads": [
            {"team": "portal", "thread_key": f"{home}/githubrepositories/portal/thr-1"},
            "/Users/alice/githubrepositories/agentteams/thr-2",
        ],
        "archived_conversations": [],
        "stalled_count": 2,
        "stalled_items": [
            {
                "severity": "low",
                "team": "portal",
                "kind": "branch",
                "anchor": "/home/bob/work/portal|main",
                "age_hours": 5.5,
            },
            {
                "severity": "high",
                "team": "agentteams",
                "kind": "worktree",
                "anchor": "/Users/alice/githubrepositories/agentteams-wt/foo",
                "age_seconds": 90000,
            },
        ],
    }
    md = _coord_stale_digest.render_stale_digest_markdown(digest)
    assert "**Teams scanned:** 9" in md
    assert "**Stalled items:** 2" in md
    assert "**Auto-retired threads:** 2" in md
    assert "| Severity | Team | Kind | Anchor | Age |" in md
    # Ranked: HIGH appears before LOW
    assert md.index("| HIGH |") < md.index("| LOW |")
    # Age formatting
    assert "1d01h" in md
    assert "5h30m" in md
    # OPSEC path normalization: no /Users/<user> or /home/<user>
    assert "/Users/alice" not in md
    assert "/home/bob" not in md
    if home != "/":
        assert home not in md
    assert "~/githubrepositories/agentteams-wt/foo" in md
    assert "~/work/portal\\|main" in md
    # Auto-retired threads summary
    assert "## Auto-Retired Threads (2)" in md
    assert "~/githubrepositories/portal/thr-1" in md
    assert "~/githubrepositories/agentteams/thr-2" in md


def test_dashboard_get_api_stale_digest_and_html_panel(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    bus_dir.mkdir()
    teams_file = tmp_path / "teams.json"
    teams_file.write_text(json.dumps({"teams": {}}) + "\n", encoding="utf-8")

    httpd, _ = coord_dashboard.create_dashboard_server(
        bus_dir=bus_dir, teams_file=teams_file, host="127.0.0.1", port=0
    )
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        def get(path: str) -> tuple[int, str, str]:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            conn.request("GET", path)
            resp = conn.getresponse()
            ctype = resp.getheader("Content-Type") or ""
            body = resp.read().decode("utf-8")
            conn.close()
            return resp.status, ctype, body

        # Empty digest when missing
        st, ctype, body = get("/api/stale-digest")
        assert st == 200
        assert "application/json" in ctype
        assert json.loads(body) == EMPTY_DIGEST

        # Populated digest
        payload = {
            "generated_at": 1734360123.0,
            "teams_scanned": 4,
            "retired_count": 1,
            "retired_threads": ["thr-old"],
            "archived_conversations": [],
            "stalled_count": 1,
            "stalled_items": [
                {
                    "severity": "critical",
                    "team": "agentteams",
                    "kind": "session",
                    "anchor": "<script>alert(1)</script>",
                    "age_seconds": 7200,
                }
            ],
        }
        digest_path = bus_dir / _coord_stale_digest.STALE_DIGEST_FILENAME
        digest_path.write_text(json.dumps(payload), encoding="utf-8")
        st, ctype, body = get("/api/stale-digest")
        assert st == 200
        assert json.loads(body) == payload

        # Symlink rejected by endpoint
        real = tmp_path / "outside.json"
        real.write_text(json.dumps(payload), encoding="utf-8")
        digest_path.unlink()
        digest_path.symlink_to(real)
        st, _, body = get("/api/stale-digest")
        assert st == 200
        assert json.loads(body) == EMPTY_DIGEST

        # Dashboard HTML contains header tabs, Stale-Work Digest panel, UX controls, and XSS escaping helper
        st, ctype, html_doc = get("/")
        assert st == 200
        assert "text/html" in ctype
        assert 'role="tablist"' in html_doc
        assert 'id="tabQueues"' in html_doc
        assert 'id="tabDirty"' in html_doc
        assert 'id="viewQueues"' in html_doc
        assert 'id="viewDirty"' in html_doc
        assert 'id="dirtyTabCount"' in html_doc
        assert 'id="btnRefresh"' in html_doc
        assert 'id="btnRefreshNow"' in html_doc
        assert 'aria-live="polite"' in html_doc
        assert '<noscript><meta http-equiv="refresh"' in html_doc
        assert 'id="staleDigestPanel"' in html_doc
        assert "Stale-Work Digest" in html_doc
        assert "api/stale-digest" in html_doc
        assert "function escHtml(" in html_doc
        assert "loadStaleDigest()" in html_doc
    finally:
        httpd.shutdown()
        httpd.server_close()
