"""Tests for agentteams.coord_dashboard and the --coord-dashboard CLI flag."""

from __future__ import annotations

import json
import os
from pathlib import Path

from agentteams import _coord_bus, coord_dashboard
from agentteams.cli.parser import _build_parser


def test_collect_snapshot_and_render_html_team_buttons(tmp_path: Path) -> None:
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

    html_doc = coord_dashboard.render_html(snap, refresh_sec=15, server_url="http://127.0.0.1:8765/")
    assert 'class="team-btn"' in html_doc
    assert "focusTeam(" in html_doc
    assert "<th>Workspace</th>" not in html_doc


def test_cli_parser_supports_coord_dashboard_flags() -> None:
    parser = _build_parser()
    args = parser.parse_args(["--coord-dashboard", "--coord-dashboard-port", "9001", "--coord-dashboard-no-open"])
    assert args.coord_dashboard is True
    assert args.coord_dashboard_port == 9001
    assert args.coord_dashboard_no_open is True
