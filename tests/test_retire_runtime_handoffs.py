"""claude, copilot-cli and antigravity no longer emit ``references/runtime-handoffs.json`` (Phase 2 PR-8).

* each adapter's delivery mode, and who still emits the sidecar;
* ``--update`` deletes an unmodified old copy and keeps every doubtful one;
* interop and pinned sync with and without a sidecar: an edge that is lost is named, never dropped silently.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

import build_team
from agentteams import emit
from agentteams.canonical import load_canonical
from agentteams.cli import security_gate
from agentteams.cli.retire_handoff_sidecar import retire_handoff_sidecar
from agentteams.convert import convert_team
from agentteams.frameworks.claude import ClaudeAdapter
from agentteams.frameworks.registry import FRAMEWORKS, agents_dir_for
from agentteams.handoff_sidecar import SIDECAR_REL, interop_sidecar, source_loss_notices
from agentteams.interop import export_to_cai, run_interop
from agentteams.multi_sync import run_sync, sync_init
from tests.test_interop_grant_check import _LEGACY_LOG_HEADER

BRIEF = Path(__file__).resolve().parent.parent / "examples" / "software-project" / "brief.json"
RETIRED = ("claude", "copilot-cli", "antigravity")


def test_every_adapters_delivery_mode() -> None:
    modes = {fid: cls().handoff_delivery_mode() for fid, cls in FRAMEWORKS.items()}
    assert modes == {
        "copilot-vscode": "native", "goose": "native", "codex": "native",
        "agents-md": "manifest", "grok": "manifest", "wasm": "manifest",
        "claude": "none", "copilot-cli": "none", "antigravity": "none",
    }


# --- --update, through the real CLI -------------------------------------------------------------

def _cli(project: Path, framework: str, *extra: str) -> int:
    return build_team.main(["--description", str(BRIEF), "--framework", framework, "--output",
                            str(agents_dir_for(framework, project)), "--yes", "--no-scan", "--security-offline", *extra])


def _old_team(project: Path, framework: str, monkeypatch) -> Path:
    """Generate a team the way the previous version did (sidecar emitted); return the sidecar path."""
    monkeypatch.setattr(security_gate, "_assert_security_intelligence_fresh", lambda *_a, **_k: None)
    project.mkdir(exist_ok=True)
    with monkeypatch.context() as m:
        m.setattr(FRAMEWORKS[framework], "handoff_delivery_mode", lambda _self: "manifest")
        assert _cli(project, framework) == 0
    sidecar = agents_dir_for(framework, project) / SIDECAR_REL
    assert json.loads(sidecar.read_text(encoding="utf-8"))["framework"] == framework
    return sidecar


def _tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.mark.parametrize("framework", RETIRED)
def test_update_deletes_an_unmodified_sidecar_and_a_dry_run_only_reports(tmp_path, monkeypatch, capsys, framework):
    project = tmp_path / "proj"
    sidecar = _old_team(project, framework, monkeypatch)
    content, before = sidecar.read_bytes(), _tree(project)
    capsys.readouterr()

    assert _cli(project, framework, "--update", "--merge", "--dry-run") == 0
    assert "[DRY RUN] REMOVE (retired handoff sidecar, unmodified)" in capsys.readouterr().out
    assert _tree(project) == before

    assert _cli(project, framework, "--update", "--merge") == 0
    assert f"Removed {sidecar}" in capsys.readouterr().out
    assert not sidecar.exists()
    agents = agents_dir_for(framework, project)
    assert SIDECAR_REL not in json.loads((agents / "references" / "build-log.json").read_text())["file_hashes"]
    assert [p.read_bytes() for p in (agents / ".agentteams-backups").rglob("runtime-handoffs.json*")] == [content]

    assert _cli(project, framework, "--update", "--merge") == 0  # a second update neither restores nor mentions it
    captured = capsys.readouterr()
    assert not sidecar.exists() and "runtime-handoffs.json" not in captured.out + captured.err


def test_update_keeps_a_modified_sidecar_on_every_run(tmp_path, monkeypatch, capsys) -> None:
    project = tmp_path / "proj"
    sidecar = _old_team(project, "claude", monkeypatch)
    sidecar.write_text(sidecar.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    edited = sidecar.read_bytes()
    capsys.readouterr()
    assert _cli(project, "claude", "--update", "--merge") == 0
    assert sidecar.read_bytes() == edited
    assert "kept: it was modified after agentteams wrote it" in capsys.readouterr().err
    # The next log no longer records the file: the edited copy must not become "unmodified" that way.
    assert _cli(project, "claude", "--update", "--merge") == 0
    assert sidecar.read_bytes() == edited
    assert "kept: the previous build log does not record it" in capsys.readouterr().err


@pytest.mark.parametrize("framework", RETIRED)
def test_update_without_a_backup_keeps_an_unmodified_sidecar(tmp_path, monkeypatch, capsys, framework) -> None:
    project = tmp_path / "proj"
    sidecar = _old_team(project, framework, monkeypatch)
    content = sidecar.read_bytes()
    for extra in (["--dry-run"], []):
        capsys.readouterr()
        assert _cli(project, framework, "--update", "--merge", "--no-backup", *extra) == 0
        captured = capsys.readouterr()
        assert sidecar.read_bytes() == content
        assert f"{sidecar} kept: --no-backup was given" in captured.err
        assert "build log no longer records it, so later updates keep it too" in captured.err
        assert "runtime-handoffs.json" not in captured.out
    # That run's log no longer records the file, so a later update with a backup keeps it too.
    assert _cli(project, framework, "--update", "--merge") == 0
    assert sidecar.read_bytes() == content
    assert "kept: the previous build log does not record it" in capsys.readouterr().err


@pytest.mark.parametrize(("damage", "reason"), [
    (lambda copy: copy.unlink(), "is missing or unreadable"),
    (lambda copy: copy.write_bytes(copy.read_bytes() + b" "), "differs from it"),
])
def test_update_keeps_the_sidecar_when_its_backup_copy_is_bad(tmp_path, monkeypatch, capsys, damage, reason) -> None:
    project = tmp_path / "proj"
    sidecar = _old_team(project, "claude", monkeypatch)
    content, real = sidecar.read_bytes(), emit.backup_output_dir

    def spoiled(*args, **kwargs):
        made = real(*args, **kwargs)
        damage(made.backup_path / SIDECAR_REL)
        return made

    monkeypatch.setattr(emit, "backup_output_dir", spoiled)
    assert _cli(project, "claude", "--update", "--merge") == 0
    assert sidecar.read_bytes() == content
    err = capsys.readouterr().err
    assert f"{sidecar} kept: its copy in this run's backup" in err and reason in err


def test_update_still_refreshes_the_sidecar_of_a_manifest_framework(tmp_path, monkeypatch) -> None:
    project = tmp_path / "proj"
    sidecar = _old_team(project, "grok", monkeypatch)
    sidecar.write_text("{}\n", encoding="utf-8")
    assert _cli(project, "grok", "--update", "--merge") == 0
    assert json.loads(sidecar.read_text(encoding="utf-8"))["framework"] == "grok"


# --- the deletion's conditions, one at a time ---------------------------------------------------

def _case(root: Path, *, framework: str = "claude", agents_rel: str = ".claude/agents"):
    agents = root / agents_rel
    sidecar = agents / SIDECAR_REL
    sidecar.parent.mkdir(parents=True)
    sidecar.write_text(json.dumps({"framework": framework, "agents": []}), encoding="utf-8")
    log = {"framework": framework,
           "file_hashes": {SIDECAR_REL: hashlib.sha256(sidecar.read_bytes()).hexdigest()[:16]}}
    return agents, sidecar, log


def _retire(agents: Path, log: dict, *, manifest: dict | None = None, dry_run: bool = False, success: bool = True,
            framework: str = "claude", damage=None) -> bool:
    """Run the retirement with a good backup copy, which *damage* (a callable on the copy) may spoil."""
    backup = agents / ".agentteams-backups" / "20260101-000000"
    copy = backup / SIDECAR_REL
    if (agents / SIDECAR_REL).is_file() and not dry_run:
        copy.parent.mkdir(parents=True)
        shutil.copy2(agents / SIDECAR_REL, copy)
        if damage:
            damage(copy)
    return retire_handoff_sidecar(FRAMEWORKS[framework](), manifest or {}, agents, log,
                                  SimpleNamespace(dry_run=dry_run, success=success), backup_path=backup)


def test_the_plain_case_is_deleted(tmp_path: Path) -> None:
    agents, sidecar, log = _case(tmp_path)
    assert _retire(agents, log) and not sidecar.exists()


def _relink(make):
    """Replace the backup copy by a link to the live sidecar."""
    def damage(copy: Path) -> None:
        copy.unlink()
        make(copy.parents[3] / SIDECAR_REL, copy)
    return damage


@pytest.mark.parametrize(("make", "reason"), [(os.symlink, "is a symlink"), (os.link, "is the same file, not a copy")])
def test_a_backup_copy_that_is_only_a_link_does_not_count(tmp_path: Path, capsys, make, reason) -> None:
    agents, sidecar, log = _case(tmp_path)
    assert not _retire(agents, log, damage=_relink(make)) and sidecar.exists()
    assert reason in capsys.readouterr().err


def test_no_backup_path_means_no_deletion(tmp_path: Path, capsys) -> None:
    agents, sidecar, log = _case(tmp_path)
    assert not retire_handoff_sidecar(FRAMEWORKS["claude"](), {}, agents, log,
                                      SimpleNamespace(dry_run=False, success=True), backup_path=None)
    assert sidecar.exists() and "this run made no backup of it" in capsys.readouterr().err


def test_a_failed_update_deletes_nothing(tmp_path: Path) -> None:
    agents, sidecar, log = _case(tmp_path)
    assert not _retire(agents, log, success=False) and sidecar.exists()


@pytest.mark.parametrize("log", [{}, {"framework": "claude"}, {"framework": "claude", "file_hashes": {}}])
def test_an_unrecorded_sidecar_is_kept(tmp_path: Path, capsys, log) -> None:
    agents, sidecar, _ = _case(tmp_path)
    assert not _retire(agents, log) and sidecar.exists()
    assert "does not record it" in capsys.readouterr().err


def test_a_build_log_of_another_framework_proves_nothing(tmp_path: Path) -> None:
    agents, sidecar, log = _case(tmp_path)
    assert not _retire(agents, {**log, "framework": "agents-md"}) and sidecar.exists()


def test_a_sidecar_another_framework_wrote_is_kept(tmp_path: Path, capsys) -> None:
    agents, sidecar, log = _case(tmp_path, framework="agents-md")
    assert not _retire(agents, {**log, "framework": "claude"}) and sidecar.exists()
    assert "does not say that claude generated it" in capsys.readouterr().err


@pytest.mark.parametrize("link", ["file", "references", "agents"])
def test_a_symlink_anywhere_on_the_path_is_kept(tmp_path: Path, capsys, link: str) -> None:
    project = tmp_path / "proj"
    agents, sidecar, log = _case(project)
    linked = {"file": sidecar, "references": sidecar.parent, "agents": agents}[link]
    real = tmp_path / "real"
    linked.rename(real)
    linked.symlink_to(real)
    assert not _retire(agents, log)
    assert linked.is_symlink() and sidecar.is_file()
    assert "is a symlink" in capsys.readouterr().err


def test_a_dangling_symlink_is_kept(tmp_path: Path) -> None:
    agents, sidecar, log = _case(tmp_path)
    sidecar.unlink()
    sidecar.symlink_to(tmp_path / "nowhere")
    assert not _retire(agents, log) and sidecar.is_symlink()


def test_a_directory_at_the_path_is_kept(tmp_path: Path) -> None:
    agents, sidecar, log = _case(tmp_path)
    sidecar.unlink()
    sidecar.mkdir()
    assert not _retire(agents, log) and sidecar.is_dir()


def test_a_frozen_surface_keeps_its_sidecar(tmp_path: Path, capsys) -> None:
    agents, sidecar, log = _case(tmp_path, framework="copilot-cli", agents_rel=".github/agents")
    manifest = {"frozen_surfaces": ["copilot-vscode"], "existing_project_path": str(tmp_path)}
    assert not _retire(agents, log, manifest=manifest, framework="copilot-cli") and sidecar.exists()
    assert "a frozen surface owns it" in capsys.readouterr().err


def test_a_path_an_installed_agents_md_team_emits_is_kept(tmp_path: Path, capsys) -> None:
    agents, sidecar, log = _case(tmp_path, framework="antigravity", agents_rel=".agents")  # a custom --output
    manifest = {"existing_project_path": str(tmp_path)}
    (agents / "orchestrator.md").write_text("# O\n", encoding="utf-8")
    assert not _retire(agents, log, manifest=manifest, framework="antigravity") and sidecar.exists()
    assert "the installed agents-md team uses the same path" in capsys.readouterr().err


def test_a_path_interop_reads_for_an_installed_team_is_kept(tmp_path: Path, capsys) -> None:
    # <root>/.claude/references/ is where interop reads the .claude/agents team's edges.
    agents, sidecar, log = _case(tmp_path, framework="copilot-cli", agents_rel=".claude")
    manifest = {"existing_project_path": str(tmp_path)}
    claude = tmp_path / ".claude" / "agents"
    claude.mkdir()
    assert _retire(agents, log, manifest=manifest, framework="copilot-cli", dry_run=True)  # no team there yet
    (claude / "orchestrator.md").write_text("# O\n", encoding="utf-8")
    assert not _retire(agents, log, manifest=manifest, framework="copilot-cli") and sidecar.exists()
    assert "the installed claude team uses the same path" in capsys.readouterr().err


def test_antigravity_update_leaves_the_agents_md_sidecar_alone(tmp_path: Path) -> None:
    agents, sidecar, log = _case(tmp_path, framework="antigravity", agents_rel=".agents/agents")
    neighbour = tmp_path / ".agents" / SIDECAR_REL
    neighbour.parent.mkdir(parents=True)
    neighbour.write_text("{}", encoding="utf-8")
    assert _retire(agents, log, framework="antigravity")
    assert not sidecar.exists() and neighbour.exists()


# --- interop ------------------------------------------------------------------------------------

_ORCH = ("---\nname: Orchestrator\ndescription: \"Routes\"\ntools: ['read', 'edit', 'agent']\nuser-invocable: true\n"
         "handoffs:\n  - label: Delegate\n    agent: worker\n    prompt: \"Do it.\"\n    send: false\n---\n\n"
         "# Orchestrator\n\nAsk @worker.\n")
_WORKER = "---\nname: Worker\ndescription: \"Works\"\ntools: ['read']\n---\n\n# Worker\n\nWorks.\n"


def _vscode(root: Path) -> Path:
    agents = root / ".github" / "agents"
    agents.mkdir(parents=True)
    (agents / "orchestrator.agent.md").write_text(_ORCH, encoding="utf-8")
    (agents / "worker.agent.md").write_text(_WORKER, encoding="utf-8")
    (root / ".github" / "copilot-instructions.md").write_text(
        "# Team\n\n<!-- AGENTTEAMS:BEGIN project_overview v=1 -->\nOVERVIEW\n"
        "<!-- AGENTTEAMS:END project_overview -->\n", encoding="utf-8")
    return agents


def _edges(cai: dict) -> list[tuple[str, str, str]]:
    return [(a["slug"], h["to"], h["prompt"]) for a in cai["agents"] for h in a.get("handoffs") or []]


def _project_to(framework: str, root: Path, target: Path, **kwargs):
    if framework == "antigravity":  # it does not enforce grants: a narrower source needs the recorded opt-in
        log = target / "references" / "security-decisions.log.csv"
        log.parent.mkdir(parents=True)
        log.write_text(_LEGACY_LOG_HEADER, encoding="utf-8")
    return run_interop(_vscode(root), framework, target, allow_cooperative="orchestrator,worker"
                       if framework == "antigravity" else None, **kwargs)


def _write_sidecar(agents: Path, framework: str) -> Path:
    sidecar = interop_sidecar(agents)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text(json.dumps({"schema_version": "1.0", "framework": framework, "agents": [
        {"agent": "orchestrator", "handoffs": [
            {"label": "Delegate", "agent": "worker", "prompt": "Do it.", "send": False}]}]}), encoding="utf-8")
    return sidecar


@pytest.mark.parametrize("framework", RETIRED)
def test_a_retired_target_gets_no_sidecar_and_the_import_says_so(tmp_path: Path, framework: str) -> None:
    target = agents_dir_for(framework, tmp_path / "out")
    result = _project_to(framework, tmp_path / "src", target)
    assert result.success and not interop_sidecar(target).exists()
    assert [n for n in result.notices if n.startswith("[HANDOFFS] 1 typed handoff edge(s) are not carried")]


@pytest.mark.parametrize("framework", RETIRED)
def test_a_retired_source_with_a_sidecar_keeps_its_edges(tmp_path: Path, framework: str) -> None:
    source = agents_dir_for(framework, tmp_path / "mid")
    _project_to(framework, tmp_path / "src", source)
    _write_sidecar(source, framework)
    assert _edges(export_to_cai(source, framework)) == [("orchestrator", "worker", "Do it.")]
    target = tmp_path / "out" / ".github" / "agents"
    result = run_interop(source, "copilot-vscode", target, source_framework=framework)
    assert not [n for n in result.notices if n.startswith("[HANDOFFS]")]
    assert 'agent: "worker"' in (target / "orchestrator.agent.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("framework", RETIRED)
def test_a_retired_source_without_a_sidecar_is_flat_and_says_so(tmp_path: Path, framework: str) -> None:
    source = agents_dir_for(framework, tmp_path / "mid")
    _project_to(framework, tmp_path / "src", source)
    assert _edges(export_to_cai(source, framework)) == []
    for dry_run in (True, False):
        result = run_interop(source, "copilot-vscode", tmp_path / "out" / ".github" / "agents", dry_run=dry_run,
                             source_framework=framework)
        assert [n for n in result.notices
                if n.startswith(f"[HANDOFFS] no typed handoff edges were recovered from this {framework} team")]


@pytest.mark.parametrize(("framework", "detected"), [("copilot-cli", "copilot-vscode"), ("antigravity", "agents-md")])
def test_the_loss_is_reported_when_the_source_is_detected_as_its_neighbour(tmp_path, framework, detected) -> None:
    source = agents_dir_for(framework, tmp_path / "mid")
    _project_to(framework, tmp_path / "src", source)
    cai = export_to_cai(source)
    assert cai["source_framework"] == detected
    (notice,) = source_loss_notices(cai, source)
    assert f"this {framework} team" in notice


def test_a_copilot_cli_source_taken_for_copilot_vscode_is_reported(tmp_path: Path) -> None:
    source = agents_dir_for("copilot-cli", tmp_path / "mid")
    _project_to("copilot-cli", tmp_path / "src", source)  # .github/agents: detected as copilot-vscode
    _write_sidecar(source, "copilot-cli")
    result = run_interop(source, "copilot-vscode", tmp_path / "out" / ".github" / "agents")
    assert [n for n in result.notices if "pass --interop-source-framework copilot-cli" in n]


def test_the_loss_notice_names_a_native_copy_interop_never_reads(tmp_path: Path) -> None:
    source = agents_dir_for("claude", tmp_path / "mid")
    run_interop(_vscode(tmp_path / "src"), "claude", source)
    native = source / SIDECAR_REL
    native.parent.mkdir(parents=True, exist_ok=True)
    native.write_text("{}", encoding="utf-8")
    result = run_interop(source, "canonical", tmp_path / "canon")
    assert [n for n in result.notices if str(native) in n]


def test_an_existing_target_sidecar_is_left_and_reported(tmp_path: Path) -> None:
    target = agents_dir_for("claude", tmp_path / "out")
    sidecar = _write_sidecar(target, "claude")
    before = sidecar.read_bytes()
    result = run_interop(_vscode(tmp_path / "src"), "claude", target, overwrite=True)
    assert sidecar.read_bytes() == before
    assert [n for n in result.notices if "was left as it is and is no longer updated" in n]


def test_converting_a_retired_source_to_a_native_target_says_it_is_flat(tmp_path: Path) -> None:
    source = agents_dir_for("claude", tmp_path / "mid")
    run_interop(_vscode(tmp_path / "src"), "claude", source)
    flat = convert_team(source, tmp_path / "out" / ".github" / "agents", "copilot-vscode")
    assert [n for n in flat.notices if n.startswith("[HANDOFFS]")]
    wired = convert_team(tmp_path / "src" / ".github" / "agents", tmp_path / "o2" / ".codex" / "agents", "codex")
    assert not [n for n in wired.notices if n.startswith("[HANDOFFS]")]


# --- pinned sync --------------------------------------------------------------------------------

def test_a_claude_pin_whose_old_sidecar_is_gone_does_not_empty_the_hub(tmp_path: Path) -> None:
    run_interop(_vscode(tmp_path / "src"), "claude", agents_dir_for("claude", tmp_path))
    claude = agents_dir_for("claude", tmp_path)
    pinned = claude / "orchestrator.md"  # a layout difference that a re-render would normalise away
    pinned.write_text(pinned.read_text(encoding="utf-8") + "\n\n", encoding="utf-8")
    before = pinned.read_bytes()
    sidecar = _write_sidecar(claude, "claude")
    assert not [n for n in sync_init(tmp_path, pin="claude", frameworks=["claude", "copilot-vscode"]).notices
                if n.startswith("[HANDOFFS]")]
    vscode = tmp_path / ".github" / "agents" / "orchestrator.agent.md"
    assert 'agent: "worker"' in vscode.read_text(encoding="utf-8")

    sidecar.unlink()
    for n in (1, 2):  # the second pass has a baseline without the edges
        worker = claude / "worker.md"
        worker.write_text(worker.read_text(encoding="utf-8") + f"\nEdit {n}.\n", encoding="utf-8")
        run_sync(tmp_path)
        hub = load_canonical(tmp_path / ".agentteams" / "canonical")
        assert _edges(hub) == [("orchestrator", "worker", "Do it.")]
        assert pinned.read_bytes() == before  # the hub's edges alone never re-render the agent file
        assert f"Edit {n}." in (vscode.parent / "worker.agent.md").read_text(encoding="utf-8")
        assert 'agent: "worker"' in vscode.read_text(encoding="utf-8")


def test_sync_init_from_a_claude_pin_without_edges_says_so(tmp_path: Path) -> None:
    run_interop(_vscode(tmp_path / "src"), "claude", agents_dir_for("claude", tmp_path))
    result = sync_init(tmp_path, pin="claude", frameworks=["claude", "copilot-vscode"])
    assert [n for n in result.notices if n.startswith("[HANDOFFS] no typed handoff edges")]


def test_grok_pins_its_own_mode() -> None:
    assert "handoff_delivery_mode" in vars(FRAMEWORKS["grok"])
    assert issubclass(FRAMEWORKS["grok"], ClaudeAdapter)
