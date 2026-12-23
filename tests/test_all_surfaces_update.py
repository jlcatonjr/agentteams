"""Tests for --all-surfaces multi-surface update and drift warnings."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from agentteams.cli import app as cli_app
from agentteams.cli.all_surfaces_switch import (
    add_all_surfaces_arguments,
    detect_installed_surfaces,
    emit_single_surface_drift_warning,
    run_all_surfaces,
    single_surface_drift_warning,
    surface_version_drift_lines,
)
from agentteams.cli.parser import _build_parser
from agentteams.doctor import run_doctor


def _seed_surface(root: Path, rel_dir: str, *, framework: str, version: str | None = "1.6.0") -> Path:
    agents_dir = root / rel_dir
    refs = agents_dir / "references"
    refs.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {"framework": framework}
    if version is not None:
        payload["agentteams_version"] = version
    (refs / "build-log.json").write_text(json.dumps(payload), encoding="utf-8")
    return agents_dir


def test_parser_accepts_all_surfaces() -> None:
    parser = _build_parser()
    ns = parser.parse_args(["--description", "brief.json", "--update", "--merge", "--all-surfaces"])
    assert ns.all_surfaces is True


def test_detect_installed_surfaces_disambiguates_copilot_and_antigravity(tmp_path: Path) -> None:
    _seed_surface(tmp_path, ".github/agents", framework="copilot-cli", version="1.6.0")
    _seed_surface(tmp_path, ".claude/agents", framework="claude", version="1.5.6")
    _seed_surface(tmp_path, ".goose/recipes", framework="goose", version="1.4.4")
    # Antigravity lives at .agents/agents; parent .agents/ has no build-log or direct agent files
    _seed_surface(tmp_path, ".agents/agents", framework="antigravity", version="1.6.0")

    detected = detect_installed_surfaces(tmp_path)
    fws = [fw for fw, _ in detected]
    assert fws == ["copilot-cli", "claude", "goose", "antigravity"]
    assert "copilot-vscode" not in fws
    assert "agents-md" not in fws


def test_detect_installed_surfaces_skips_symlinks(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    _seed_surface(outside, "claude", framework="claude", version="1.6.0")
    project = tmp_path / "proj"
    (project / ".claude").mkdir(parents=True)
    (project / ".claude" / "agents").symlink_to(outside / "claude")

    assert detect_installed_surfaces(project) == []


def test_run_all_surfaces_refuses_without_update_or_with_output(tmp_path: Path, capsys) -> None:
    _seed_surface(tmp_path, ".github/agents", framework="copilot-vscode")
    args = argparse.Namespace(
        all_surfaces=True, update=False, output=None, project=str(tmp_path), framework="copilot-vscode"
    )
    assert run_all_surfaces(args, False, migrate_exemption=False, runner=lambda *a, **k: 0) == 2
    assert "--all-surfaces requires --update" in capsys.readouterr().err

    args2 = argparse.Namespace(
        all_surfaces=True, update=True, output=str(tmp_path / ".github/agents"),
        project=str(tmp_path), framework="copilot-vscode",
    )
    assert run_all_surfaces(args2, False, migrate_exemption=False, runner=lambda *a, **k: 2) == 2
    assert "cannot be combined with --output" in capsys.readouterr().err


def test_run_all_surfaces_invokes_runner_per_surface_and_propagates_failure(tmp_path: Path, capsys) -> None:
    _seed_surface(tmp_path, ".github/agents", framework="copilot-vscode", version="1.6.0")
    _seed_surface(tmp_path, ".claude/agents", framework="claude", version="1.5.0")
    _seed_surface(tmp_path, ".codex/agents", framework="codex", version="1.4.4")

    calls: list[tuple[str, str, bool]] = []

    def fake_runner(sub_args, strict, *, migrate_exemption):
        calls.append((sub_args.framework, Path(sub_args.output).relative_to(tmp_path).as_posix(), sub_args.all_surfaces))
        return 1 if sub_args.framework == "claude" else 0

    args = argparse.Namespace(
        all_surfaces=True, update=True, output=None, project=str(tmp_path), framework="copilot-vscode"
    )
    rc = run_all_surfaces(args, False, migrate_exemption=False, runner=fake_runner)
    assert rc == 1
    assert calls == [
        ("copilot-vscode", ".github/agents", False),
        ("claude", ".claude/agents", False),
        ("codex", ".codex/agents", False),
    ]
    out = capsys.readouterr().out
    assert "Multi-surface update: 3 surface(s) detected" in out
    assert "FAILED (exit 1)" in out


def test_single_surface_drift_warning_reports_drifted_peers_and_respects_json(tmp_path: Path, capsys) -> None:
    _seed_surface(tmp_path, ".github/agents", framework="copilot-vscode", version="1.6.0")
    _seed_surface(tmp_path, ".claude/agents", framework="claude", version="1.4.4")

    lines = single_surface_drift_warning(tmp_path, "copilot-vscode")
    joined = "\n".join(lines)
    assert "left 1 other surface(s) at a different version" in joined
    assert "claude (.claude/agents: 1.4.4)" in joined
    assert "--all-surfaces --update --merge" in joined

    # JSON mode must stay silent on stderr/stdout
    json_args = argparse.Namespace(
        update=True, all_surfaces=False, json=True, project=str(tmp_path),
        framework="copilot-vscode", output=None,
    )
    emit_single_surface_drift_warning(json_args)
    assert capsys.readouterr().err == ""


def test_doctor_surface_version_drift_fails_when_drifted(tmp_path: Path, capsys) -> None:
    _seed_surface(tmp_path, ".github/agents", framework="copilot-vscode", version="1.6.0")
    _seed_surface(tmp_path, ".claude/agents", framework="claude", version="1.6.0")
    assert surface_version_drift_lines(tmp_path) == ([], 0)
    assert run_doctor(str(tmp_path)) == 0
    capsys.readouterr()

    _seed_surface(tmp_path, ".goose/recipes", framework="goose", version="1.4.1")
    lines, fails = surface_version_drift_lines(tmp_path)
    assert fails == 1
    assert any("FAIL Surface version drift detected across 3 installed surfaces" in line for line in lines)
    assert any("goose (.goose/recipes: 1.4.1)" in line for line in lines)

    rc = run_doctor(str(tmp_path))
    assert rc == 1
    out = capsys.readouterr().out
    assert "Surface version drift" in out
    assert "goose (.goose/recipes: 1.4.1)" in out


def test_public_functions_reject_invalid_types(tmp_path: Path) -> None:
    with pytest.raises(TypeError):
        add_all_surfaces_arguments("not-a-parser")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        detect_installed_surfaces(str(tmp_path))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        surface_version_drift_lines(str(tmp_path))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        single_surface_drift_warning(str(tmp_path), "claude")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        single_surface_drift_warning(tmp_path, 123)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        single_surface_drift_warning(tmp_path, "claude", "not-a-path")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        emit_single_surface_drift_warning({"update": True})  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        run_all_surfaces("not-ns", False, migrate_exemption=False, runner=lambda *a, **k: 0)  # type: ignore[arg-type]
    ns = argparse.Namespace(all_surfaces=True, update=True, output=None, project=str(tmp_path))
    with pytest.raises(TypeError):
        run_all_surfaces(ns, "yes", migrate_exemption=False, runner=lambda *a, **k: 0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        run_all_surfaces(ns, False, migrate_exemption="no", runner=lambda *a, **k: 0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        run_all_surfaces(ns, False, migrate_exemption=False, runner="not-callable")  # type: ignore[arg-type]


def test_missing_or_file_project_root_fails_fast(tmp_path: Path, capsys) -> None:
    missing = tmp_path / "does-not-exist"
    file_path = tmp_path / "a-file.txt"
    file_path.write_text("hi", encoding="utf-8")

    for fn in (detect_installed_surfaces, surface_version_drift_lines):
        with pytest.raises(FileNotFoundError):
            fn(missing)
        with pytest.raises(NotADirectoryError):
            fn(file_path)

    with pytest.raises(FileNotFoundError):
        single_surface_drift_warning(missing, "claude")
    with pytest.raises(NotADirectoryError):
        single_surface_drift_warning(file_path, "claude")

    args = argparse.Namespace(
        all_surfaces=True, update=True, output=None, project=str(missing), framework="copilot-vscode"
    )
    assert run_all_surfaces(args, False, migrate_exemption=False, runner=lambda *a, **k: 0) == 2
    assert "does not exist" in capsys.readouterr().err


def test_resolves_existing_project_path_from_description_when_project_omitted(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    _seed_surface(proj, ".github/agents", framework="copilot-vscode", version="1.6.0")
    _seed_surface(proj, ".claude/agents", framework="claude", version="1.5.0")
    brief = tmp_path / "brief.json"
    brief.write_text(json.dumps({"existing_project_path": str(proj)}), encoding="utf-8")

    seen: list[str] = []

    def fake_runner(sub_args, strict, *, migrate_exemption):
        seen.append(sub_args.framework)
        return 0

    args = argparse.Namespace(
        all_surfaces=True, update=True, output=None, project=None,
        description=str(brief), framework="copilot-vscode",
    )
    rc = run_all_surfaces(args, False, migrate_exemption=False, runner=fake_runner)
    assert rc == 0
    assert seen == ["copilot-vscode", "claude"]


def test_self_all_surfaces_app_dispatch_updates_all_module_surfaces(tmp_path: Path, monkeypatch, capsys) -> None:
    _seed_surface(tmp_path, ".github/agents", framework="copilot-vscode", version="1.6.0")
    _seed_surface(tmp_path, ".claude/agents", framework="claude", version="1.5.0")
    self_desc = tmp_path / ".github" / "agents" / "_build-description.json"
    self_desc.write_text(json.dumps({"project_goal": "Self test"}), encoding="utf-8")

    dispatched: list[tuple[str, str, bool]] = []

    def fake_run_generate(sub_args, strict_manual_placeholders, *, migrate_exemption=False):
        dispatched.append((sub_args.framework, sub_args.output, sub_args.all_surfaces))
        return 0

    monkeypatch.setattr(cli_app, "_SCRIPT_DIR", tmp_path)
    monkeypatch.setattr(cli_app, "run_generate", fake_run_generate)

    rc = cli_app.main(["--self", "--all-surfaces", "--update", "--merge"])
    assert rc == 0
    assert dispatched == [
        ("copilot-vscode", str((tmp_path / ".github/agents").resolve()), False),
        ("claude", str((tmp_path / ".claude/agents").resolve()), False),
    ]

    # Passing --output explicitly with --self --all-surfaces must still be refused
    rc_bad = cli_app.main([
        "--self", "--all-surfaces", "--update", "--output", str(tmp_path / ".github/agents"),
    ])
    assert rc_bad == 2
    assert "cannot be combined with --output" in capsys.readouterr().err


def test_corrupt_build_log_warns_to_stderr_and_surfaces_in_drift_lines(tmp_path: Path, capsys) -> None:
    _seed_surface(tmp_path, ".github/agents", framework="copilot-vscode", version="1.6.0")
    bad_dir = tmp_path / ".claude" / "agents" / "references"
    bad_dir.mkdir(parents=True)
    (bad_dir / "build-log.json").write_text("{corrupt json", encoding="utf-8")

    lines, fails = surface_version_drift_lines(tmp_path)
    err = capsys.readouterr().err
    assert fails == 1
    assert "unreadable/corrupt build-log.json" in err
    assert any("unreadable/corrupt build-log.json" in line for line in lines)
    assert any("FAIL Surface version drift detected across 2 installed surfaces" in line for line in lines)
