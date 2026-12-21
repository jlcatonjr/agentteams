"""Tests for agentteams.coord_dashboard, agentteams._ide_launcher, and --coord-dashboard CLI."""

from __future__ import annotations

import http.client
import json
import os
import stat
import threading
from pathlib import Path
from unittest import mock

import pytest

from agentteams import _coord_bus, _ide_launcher, coord_dashboard
from agentteams.cli.parser import _build_parser


def test_collect_snapshot_and_render_html_team_buttons_and_ide_selector(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    repo = tmp_path / "agentteams"
    repo.mkdir()
    teams_file = tmp_path / "teams.json"
    teams_file.write_text(json.dumps({"teams": {"agentteams": str(repo)}}) + "\n", encoding="utf-8")
    if os.name == "posix":
        os.chmod(teams_file, 0o600)

    _coord_bus.enqueue_message(
        bus_dir,
        recipient="agentteams",
        sender="infrastructure-management",
        subject="dashboard test",
        body="hello",
    )

    snap = coord_dashboard.collect_snapshot(bus_dir, teams_file)
    assert snap["totals"]["teams"] == 1
    assert snap["totals"]["mapped"] == 1
    assert snap["totals"]["new"] == 1

    html_doc = coord_dashboard.render_html(
        snap,
        refresh_sec=15,
        server_url="http://127.0.0.1:8765/",
        csrf_token="test-csrf-token",
    )
    assert 'class="team-btn"' in html_doc
    assert "focusTeam(" in html_doc
    assert 'id="ideSelect"' in html_doc
    assert "Auto (Active / Last Used)" in html_doc
    assert "X-Coord-CSRF" in html_doc
    assert "test-csrf-token" in html_doc
    for slug in _ide_launcher.IDE_SLUGS:
        assert f'value="{slug}"' in html_doc


def test_cli_parser_supports_coord_dashboard_flags() -> None:
    parser = _build_parser()
    args = parser.parse_args(["--coord-dashboard", "--coord-dashboard-port", "9001", "--coord-dashboard-no-open"])
    assert args.coord_dashboard is True
    assert args.coord_dashboard_port == 9001
    assert args.coord_dashboard_no_open is True


def test_ide_registry_contains_exact_10_allowlisted_ides_and_is_immutable() -> None:
    expected = {
        "antigravity",
        "vscode",
        "android-studio",
        "positron",
        "codex",
        "claude",
        "goose",
        "grok",
        "cursor",
        "zed",
    }
    assert set(_ide_launcher.IDE_REGISTRY.keys()) == expected
    with pytest.raises(TypeError):
        _ide_launcher.IDE_REGISTRY["evil"] = None  # type: ignore[index]


def test_macos_zorder_skips_browsers_and_picks_frontmost_ide() -> None:
    sample = (
        '1) "Google Chrome" ASN:0x0-0x1:\n'
        '   bundleID="com.google.Chrome"\n'
        '2) "Safari" ASN:0x0-0x2:\n'
        '   bundleID="com.apple.Safari"\n'
        '3) "Positron" ASN:0x0-0x3:\n'
        '   bundleID="co.posit.positron"\n'
        '4) "Visual Studio Code" ASN:0x0-0x4:\n'
        '   bundleID="com.microsoft.VSCode"\n'
    )

    def fake_probe(argv: list[str]) -> str:
        # visibleProcessList empty -> fall back to ``lsappinfo list``.
        return sample if argv[-1] == "list" else ""

    assert _ide_launcher.detect_active_ide_macos(run_probe=fake_probe) == "positron"


# ``lsappinfo list`` is in launch order: Code (earlier ASN) precedes Positron.
_LSAPPINFO_LIST_LAUNCH_ORDER = (
    '1) "Code" ASN:0x0-0x10010:\n'
    '   bundleID="com.microsoft.VSCode"\n'
    '2) "Google Chrome" ASN:0x0-0xf00f:\n'
    '   bundleID="com.google.Chrome"\n'
    '3) "Positron" ASN:0x0-0x66e66e:\n'
    '   bundleID="co.posit.positron"\n'
)


def test_macos_visible_process_list_zorder_beats_launch_order() -> None:
    visible = 'ASN:0x0-0xf00f-"Google_Chrome": ASN:0x0-0x66e66e-"Positron": ASN:0x0-0x10010-"Code": \n'
    calls: list[list[str]] = []

    def fake_probe(argv: list[str]) -> str:
        calls.append(argv)
        return visible if argv[-1] == "visibleProcessList" else _LSAPPINFO_LIST_LAUNCH_ORDER

    assert _ide_launcher.detect_active_ide_macos(run_probe=fake_probe) == "positron"
    # The launch-order probe is not consulted when the z-order probe answers.
    assert calls == [["/usr/bin/lsappinfo", "visibleProcessList"]]
    # The launch-order output alone would have picked VS Code: the bug this guards.
    assert _ide_launcher.detect_active_ide_macos(
        run_probe=lambda argv: _LSAPPINFO_LIST_LAUNCH_ORDER if argv[-1] == "list" else ""
    ) == "vscode"


def test_macos_visible_process_list_decodes_underscored_names() -> None:
    visible = 'ASN:0x0-0x1-"Brave_Browser": ASN:0x0-0x2-"Android_Studio": ASN:0x0-0x3-"Code": '
    assert _ide_launcher._parse_lsappinfo_visible_process_list(visible)[0] in ("Brave_Browser", "Brave Browser")
    detected = _ide_launcher.detect_active_ide_macos(
        run_probe=lambda argv: visible if argv[-1] == "visibleProcessList" else ""
    )
    assert detected == _ide_launcher._match_token_to_ide("Android Studio")
    assert detected is not None


def test_macos_visible_process_list_prefers_activation_zorder_over_launch_asn() -> None:
    def fake_probe(argv: list[str]) -> str:
        if "visibleProcessList" in argv:
            return (
                'ASN:0x0-0xf00f-"Google_Chrome": '
                'ASN:0x0-0x66e66e-"Positron": '
                'ASN:0x0-0x10010-"Code": '
                'ASN:0x0-0x2e02e-"Finder"\n'
            )
        # lsappinfo list puts Code before Positron due to earlier launch ASN.
        return (
            '1) "Code" ASN:0x0-0x10010:\n'
            '   bundleID="com.microsoft.VSCode"\n'
            '2) "Positron" ASN:0x0-0x66e66e:\n'
            '   bundleID="co.posit.positron"\n'
        )

    assert _ide_launcher.detect_active_ide_macos(run_probe=fake_probe) == "positron"


def test_linux_zorder_reverses_ewmh_stacking_and_skips_browsers() -> None:
    def fake_probe(argv: list[str]) -> str:
        if "_NET_CLIENT_LIST_STACKING" in argv:
            return "_NET_CLIENT_LIST_STACKING(WINDOW): window id # 0x1, 0x2, 0x3\n"
        if "0x3" in argv:
            return 'WM_CLASS(STRING) = "google-chrome", "Chrome"\n'
        if "0x2" in argv:
            return 'WM_CLASS(STRING) = "codex", "Codex"\n'
        if "0x1" in argv:
            return 'WM_CLASS(STRING) = "code", "Code"\n'
        return ""

    assert _ide_launcher.detect_active_ide_linux(run_probe=fake_probe) == "codex"


def test_mru_write_and_read_atomic_0600_and_rejects_symlinks_oversize_and_unknown_ide(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    mru_path = _ide_launcher.write_last_ide(bus_dir, "positron")
    assert mru_path == bus_dir / _ide_launcher.MRU_FILENAME
    if os.name == "posix":
        assert stat.S_IMODE(mru_path.stat().st_mode) == 0o600
    assert _ide_launcher.read_last_ide(bus_dir) == "positron"

    # Reject non-allowlisted IDE on write
    with pytest.raises(ValueError):
        _ide_launcher.write_last_ide(bus_dir, "evil-shell")

    # Reject oversized file (>4096 bytes) on read
    mru_path.write_text(json.dumps({"ide": "vscode", "pad": "x" * 5000}), encoding="utf-8")
    assert _ide_launcher.read_last_ide(bus_dir) is None

    # Reject unknown IDE in JSON on read
    mru_path.write_text(json.dumps({"ide": "not-an-ide"}), encoding="utf-8")
    assert _ide_launcher.read_last_ide(bus_dir) is None

    # Reject symlinked MRU file on read and write
    target = tmp_path / "real.json"
    target.write_text(json.dumps({"ide": "vscode"}), encoding="utf-8")
    mru_path.unlink()
    mru_path.symlink_to(target)
    assert _ide_launcher.read_last_ide(bus_dir) is None
    with pytest.raises(ValueError, match="symlink"):
        _ide_launcher.write_last_ide(bus_dir, "vscode")


def test_two_tier_resolution_priority_override_active_mru_os_installed(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    _ide_launcher.write_last_ide(bus_dir, "goose")

    # Explicit override wins
    assert _ide_launcher.resolve_target_ide(
        bus_dir, ide_override="android-studio", active_detector=lambda: "vscode"
    ) == ("android-studio", "override")

    # Invalid override fails closed
    with pytest.raises(ValueError):
        _ide_launcher.resolve_target_ide(bus_dir, ide_override="rm -rf /")

    # Tier (a) active z-order beats MRU
    assert _ide_launcher.resolve_target_ide(
        bus_dir, active_detector=lambda: "codex"
    ) == ("codex", "active_zorder")

    # Tier (b) MRU beats OS last-used when no IDE is running
    assert _ide_launcher.resolve_target_ide(
        bus_dir, active_detector=lambda: None, os_last_used_detector=lambda: "claude"
    ) == ("goose", "mru_file")

    # OS last-used fallback when MRU absent
    (bus_dir / _ide_launcher.MRU_FILENAME).unlink()
    assert _ide_launcher.resolve_target_ide(
        bus_dir, active_detector=lambda: None, os_last_used_detector=lambda: "claude"
    ) == ("claude", "os_last_used")

    # Installed fallback when both MRU and OS metadata absent
    assert _ide_launcher.resolve_target_ide(
        bus_dir,
        active_detector=lambda: None,
        os_last_used_detector=lambda: None,
        installed_detector=lambda: "zed",
    ) == ("zed", "installed_fallback")


def test_control_chars_rejected_in_repo_path() -> None:
    with pytest.raises(ValueError, match="control"):
        _ide_launcher.validate_repo_path_chars("/tmp/repo\n;id")
    with pytest.raises(ValueError, match="control"):
        _ide_launcher.validate_repo_path_chars("/tmp/repo\x00bad")


def test_focus_or_open_passes_osascript_argv_with_double_dash_and_shell_false(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    repo = tmp_path / "parent" / "myrepo"
    repo.mkdir(parents=True)

    captured_calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(argv: list[str], **kwargs: object) -> mock.MagicMock:
        captured_calls.append((argv, kwargs))
        res = mock.MagicMock()
        res.returncode = 0
        res.stdout = "focused:Positron\n"
        return res

    with mock.patch("agentteams._ide_launcher.subprocess.run", side_effect=fake_run):
        out = _ide_launcher.focus_or_open_workspace(
            repo,
            bus_dir=bus_dir,
            ide_override="positron",
            platform_name="darwin",
        )

    assert out["ok"] is True
    assert out["ide"] == "positron"
    assert out["action"] == "focused:Positron"
    assert _ide_launcher.read_last_ide(bus_dir) == "positron"
    argv, kwargs = captured_calls[0]
    assert argv[0] == "/usr/bin/osascript"
    assert argv[1] == "-e"
    assert argv[3] == "--"
    assert argv[4:] == ["Positron", "myrepo", "parent"]
    assert kwargs["shell"] is False
    assert float(kwargs["timeout"]) <= 2.0  # type: ignore[arg-type]


def test_post_api_focus_enforces_host_origin_csrf_ctype_and_fleet_repo(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    repo = tmp_path / "agentteams"
    repo.mkdir()
    other_repo = tmp_path / "other"
    other_repo.mkdir()
    teams_file = tmp_path / "teams.json"
    teams_file.write_text(json.dumps({"teams": {"agentteams": str(repo)}}) + "\n", encoding="utf-8")

    # Non-loopback host refused
    with pytest.raises(ValueError, match="loopback"):
        coord_dashboard.create_dashboard_server(bus_dir=bus_dir, teams_file=teams_file, host="0.0.0.0", port=0)

    focused: list[tuple[Path, str | None]] = []

    def fake_focus(rp: Path, ide: str | None) -> dict[str, object]:
        focused.append((rp, ide))
        return {"ok": True, "ide": ide or "positron", "action": "focused:Positron", "workspace": str(rp)}

    httpd, token = coord_dashboard.create_dashboard_server(
        bus_dir=bus_dir,
        teams_file=teams_file,
        host="127.0.0.1",
        port=0,
        focus_fn=fake_focus,
    )
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        def post(headers: dict[str, str], body: bytes) -> tuple[int, dict[str, object]]:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            conn.request("POST", "/api/focus", body=body, headers=headers)
            resp = conn.getresponse()
            data = json.loads(resp.read().decode("utf-8"))
            conn.close()
            return resp.status, data

        valid_headers = {
            "Host": f"127.0.0.1:{port}",
            "Origin": f"http://127.0.0.1:{port}",
            "X-Coord-CSRF": token,
            "Content-Type": "application/json",
        }
        valid_body = json.dumps({"team": "agentteams", "ide": "positron"}).encode("utf-8")

        # Bad Host (DNS rebinding) -> 403
        st, _ = post({**valid_headers, "Host": f"evil.com:{port}"}, valid_body)
        assert st == 403

        # Bad Origin -> 403
        st, _ = post({**valid_headers, "Origin": "http://evil.com"}, valid_body)
        assert st == 403

        # Missing / wrong CSRF -> 403
        st, _ = post({**valid_headers, "X-Coord-CSRF": "wrong"}, valid_body)
        assert st == 403

        # Wrong Content-Type -> 415
        st, _ = post({**valid_headers, "Content-Type": "text/plain"}, valid_body)
        assert st == 415

        # Non-allowlisted IDE -> 400
        st, _ = post(valid_headers, json.dumps({"team": "agentteams", "ide": "evil"}).encode("utf-8"))
        assert st == 400

        # Traversal / mismatched repo_path -> 403
        st, _ = post(
            valid_headers,
            json.dumps({"team": "agentteams", "repo_path": str(other_repo)}).encode("utf-8"),
        )
        assert st == 403

        # Valid request -> 200
        st, data = post(valid_headers, valid_body)
        assert st == 200
        assert data["ok"] is True
        assert focused == [(repo.resolve(), "positron")]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_dashboard_local_ci_column_tooltip_modal_and_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    import os
    import urllib.request
    from agentteams import _coord_dashboard_ci, coord_dashboard
    from agentteams.local_ci import active_run_file_path, derive_repo_id, receipt_file_path

    bus = tmp_path / "bus"
    (bus / "demo" / "new").mkdir(parents=True)
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    import subprocess
    subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
    teams_file = tmp_path / "teams.json"
    teams_file.write_text(json.dumps({"teams": {"demo": str(repo)}}), encoding="utf-8")

    state_root = tmp_path / "local-ci-state"
    monkeypatch.setattr(_coord_dashboard_ci, "_default_state_root", lambda receipt_dir=None: receipt_dir or state_root)

    repo_id = derive_repo_id(repo)
    # Seed 1 live active run (current pid) + 1 dead pid (99999999) + 1 recent receipt
    live_path = active_run_file_path(repo_id, os.getpid(), receipt_dir=state_root)
    live_path.parent.mkdir(parents=True, exist_ok=True)
    live_path.write_text(json.dumps({
        "schema_version": 1,
        "pid": os.getpid(),
        "repo_id": repo_id,
        "commit_sha": "a" * 40,
        "started_at_utc": "2026-12-19T12:00:00Z",
        "current_check": "pytest-core-gates",
        "checks_total": 2,
        "checks_completed": 1,
        "checks": [
            {"name": "man-page-diff", "status": "pass", "duration_s": 0.5, "exit_code": 0},
            {"name": "pytest-core-gates", "status": "running", "duration_s": None, "exit_code": None},
        ],
    }), encoding="utf-8")

    dead_path = active_run_file_path(repo_id, 99999999, receipt_dir=state_root)
    dead_path.write_text(json.dumps({"pid": 99999999, "commit_sha": "b" * 40}), encoding="utf-8")

    rcpt_path = receipt_file_path(repo_id, "c" * 40, receipt_dir=state_root)
    rcpt_path.write_text(json.dumps({
        "commit_sha": "c" * 40,
        "overall_status": "pass",
        "container_leg": "ran",
        "clean_tree": True,
        "finished_at_utc": "2026-12-19T11:55:00Z",
        "checks": [
            {"name": "man-page-diff", "status": "pass", "exit_code": 0, "duration_s": 0.5},
            {"name": "pytest-core-gates", "status": "pass", "exit_code": 0, "duration_s": 20.0},
        ],
    }), encoding="utf-8")

    snap = coord_dashboard.collect_snapshot(bus, teams_file)
    (row,) = [r for r in snap["teams"] if r["team"] == "demo"]
    assert row["ci_executing"] == 1
    assert "pytest-core-gates" in row["ci_tooltip"]

    html_doc = coord_dashboard.render_html(snap, refresh_sec=30, server_url="http://127.0.0.1:0/", csrf_token="tok")
    assert "<th># CIs Executing</th>" in html_doc
    assert 'id="ciBackdrop"' in html_doc
    assert 'onclick="openCiModal(this.dataset.team)"' in html_doc
    assert 'if(event.target===this){closeCiModal();}' in html_doc

    server, _tok = coord_dashboard.create_dashboard_server(bus_dir=bus, teams_file=teams_file, port=0)
    import threading
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        port = server.server_address[1]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/local-ci?team=demo", timeout=5) as resp:
            detail = json.loads(resp.read().decode("utf-8"))
        assert detail["team"] == "demo"
        assert detail["executing_count"] == 1
        assert len(detail["active_runs"]) == 1
        assert detail["active_runs"][0]["est_remaining_s"] == 20.0
        assert len(detail["recent_receipts"]) == 1
    finally:
        server.shutdown()
        server.server_close()


def test_dashboard_ci_combines_local_and_github_actions_and_active_filter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    import subprocess
    from agentteams import _coord_dashboard_ci, coord_dashboard

    assert _coord_dashboard_ci._parse_github_slug("https://github.com/jlcatonjr/agentteams.git") == "jlcatonjr/agentteams"
    assert _coord_dashboard_ci._parse_github_slug("git@github.com:jlcatonjr/researchteam.git") == "jlcatonjr/researchteam"
    assert _coord_dashboard_ci._parse_github_slug("ssh://git@github.com/org/repo") == "org/repo"
    assert _coord_dashboard_ci._parse_github_slug("https://gitlab.com/org/repo.git") is None

    bus = tmp_path / "bus"
    (bus / "demo" / "new").mkdir(parents=True)
    repo = tmp_path / "demo-repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-b", "main"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(repo), "remote", "add", "origin", "https://github.com/jlcatonjr/demo.git"],
        check=True,
        capture_output=True,
    )
    teams_file = tmp_path / "teams.json"
    teams_file.write_text(json.dumps({"teams": {"demo": str(repo)}}), encoding="utf-8")

    state_root = tmp_path / "local-ci-state"
    monkeypatch.setattr(_coord_dashboard_ci, "_default_state_root", lambda receipt_dir=None: receipt_dir or state_root)
    _coord_dashboard_ci._REPO_META_CACHE.clear()
    _coord_dashboard_ci._CLOUD_CI_CACHE.clear()

    sample_cloud = _coord_dashboard_ci._parse_cloud_runs_payload({
        "workflow_runs": [
            {
                "id": 101,
                "name": "CI",
                "head_branch": "v1.7.1",
                "head_sha": "abcdef1234567890",
                "status": "in_progress",
                "conclusion": None,
                "run_started_at": "2026-12-19T17:00:00Z",
                "html_url": "https://github.com/jlcatonjr/demo/actions/runs/101",
            },
            {
                "id": 100,
                "name": "CI",
                "head_branch": "main",
                "head_sha": "111111222222",
                "status": "completed",
                "conclusion": "success",
                "updated_at": "2026-12-19T16:00:00Z",
                "html_url": "javascript:alert(1)",
            },
        ]
    })
    assert sample_cloud["cloud_executing_count"] == 1
    assert sample_cloud["cloud_active_runs"][0]["html_url"] == "https://github.com/jlcatonjr/demo/actions/runs/101"
    assert sample_cloud["cloud_recent_runs"][0]["html_url"] == ""

    monkeypatch.setattr(_coord_dashboard_ci, "_fetch_github_actions_runs", lambda slug, timeout=5.0: sample_cloud)
    # Seed cache via detail call (sync) and verify snapshot + HTML rendering
    detail = _coord_dashboard_ci.get_team_local_ci_detail("demo", {"demo": repo}, include_cloud=True)
    assert detail["github_repo"] == "jlcatonjr/demo"
    assert detail["cloud_executing_count"] == 1
    assert detail["executing_count"] == 1

    snap = coord_dashboard.collect_snapshot(bus, teams_file)
    assert snap["totals"]["ci_executing"] == 1
    (row,) = [r for r in snap["teams"] if r["team"] == "demo"]
    assert row["ci_executing"] == 1
    assert "[GHA] CI" in row["ci_tooltip"]

    html_doc = coord_dashboard.render_html(snap, refresh_sec=30, server_url="http://127.0.0.1:0/", csrf_token="tok")
    assert 'data-active="1"' in html_doc
    assert "CI: 1" in html_doc
