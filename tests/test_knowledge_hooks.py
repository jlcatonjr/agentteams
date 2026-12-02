"""The git hooks and the Claude Stop hook that carry the knowledge refresh."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agentteams import git_hooks, knowledge_hooks as kh
from agentteams.frameworks._knowledge_hook_emit import (
    DIGEST_PLACEHOLDER, EXAMPLE_REL, KIT_DIR_REL, LAUNCHER_REL, SESSION_LAUNCHER_REL, knowledge_hook_files,
    session_hook_files,
)

HOOKS = ("pre-commit", "pre-push", "post-merge", "post-rewrite")


def _git(root: Path, *args: str, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, **kw)


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    _git(root, "init", "-q", check=True)
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(root, "config", k, v, check=True)
    return root


@pytest.mark.parametrize("hook", HOOKS)
def test_block_keeps_the_entry_status_and_stages_nothing(hook: str) -> None:
    block = kh.render_block(hook, "/opt/at")
    assert block.startswith(kh.BEGIN + "\n_at_kn_rc=$?\n")
    assert block.endswith("(exit $_at_kn_rc)\n" + kh.END + "\n")
    assert "git add" not in block and "\nexit " not in block
    assert "agentteams.knowledge_refresh" in block
    assert subprocess.run(["sh", "-n"], input=block, text=True, capture_output=True).returncode == 0


def test_only_commit_and_push_can_fail_and_only_on_exit_3() -> None:
    for hook in ("pre-commit", "pre-push"):
        assert '-eq 3 ]; then _at_kn_rc=1; fi' in kh.render_block(hook)
    for hook in ("post-merge", "post-rewrite"):
        block = kh.render_block(hook)
        assert "_at_kn_rc=1" not in block and "--apply" in block


def test_pre_push_hands_standard_input_on_to_the_next_block() -> None:
    block = kh.render_block("pre-push")
    assert block.index('cat > "$_at_kn_in"') < block.index("--push-input") < block.index('exec < "$_at_kn_in"')
    assert 'rm -f "$_at_kn_in"' in block


def test_unknown_hook_is_refused() -> None:
    with pytest.raises(ValueError):
        kh.render_block("post-checkout")


def test_install_places_the_block_before_the_blocks_that_exit(repo: Path) -> None:
    res = git_hooks.install_pre_commit_hook(repo, agentteams_path="/opt/at")
    assert res.action == "created"
    hooks = repo / ".git" / "hooks"
    commit = (hooks / "pre-commit").read_text(encoding="utf-8")
    assert commit.index(kh.BEGIN) < commit.index(git_hooks._HOOK_BEGIN)
    assert commit.rstrip().endswith(git_hooks._HOOK_END)
    push = (hooks / "pre-push").read_text(encoding="utf-8")
    assert push.index(kh.BEGIN) < push.index(git_hooks._PRE_PUSH_BEGIN)
    for name in HOOKS:
        text = (hooks / name).read_text(encoding="utf-8")
        assert text.count(kh.BEGIN) == 1 and os.access(hooks / name, os.X_OK)
        assert subprocess.run(["sh", "-n", str(hooks / name)], capture_output=True).returncode == 0


def test_install_is_idempotent_and_keeps_a_project_hook_body(repo: Path) -> None:
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    (hooks / "post-merge").write_text("#!/bin/sh\necho project-hook\n", encoding="utf-8")
    git_hooks.install_pre_commit_hook(repo, agentteams_path="/opt/at")
    first = {n: (hooks / n).read_text(encoding="utf-8") for n in HOOKS}
    assert first["post-merge"].startswith("#!/bin/sh\necho project-hook\n")
    assert git_hooks.install_pre_commit_hook(repo, agentteams_path="/opt/at").action == "unchanged"
    assert {n: (hooks / n).read_text(encoding="utf-8") for n in HOOKS} == first


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_a_real_commit_prints_the_location_of_the_stale_note(repo: Path) -> None:
    """End to end: the installed hook, run by git, names the agent file that cites the deleted path."""
    (repo / ".github" / "agents").mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "deploy.sh").write_text("x\n", encoding="utf-8")
    (repo / ".github" / "agents" / "nav.agent.md").write_text(
        "---\nname: Nav\n---\n## Project-Specific Notes\n- deploy with `scripts/deploy.sh`\n", encoding="utf-8")
    _git(repo, "add", "-A", check=True)
    _git(repo, "commit", "-q", "-m", "init", check=True)
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    package_parent = str(Path(git_hooks.__file__).resolve().parents[1])
    block = kh.render_block("pre-commit", package_parent, recorded_python=sys.executable)
    (hooks / "pre-commit").write_text("#!/bin/sh\n" + block, encoding="utf-8")
    (hooks / "pre-commit").chmod(0o755)
    _git(repo, "rm", "-q", "scripts/deploy.sh", check=True)
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    done = _git(repo, "commit", "-m", "drop deploy", env=env)
    assert done.returncode == 0, done.stderr
    if "knowledge refresh" not in done.stderr:
        pytest.skip("the hook found no usable interpreter in this environment")
    assert "CITES_CHANGED_PATH .github/agents/nav.agent.md:5 [project] cites scripts/deploy.sh (deleted)" in done.stderr


# --- the Claude Stop hook ----------------------------------------------------------------

def test_emitter_returns_launcher_and_example_with_the_launchers_digest() -> None:
    files = dict(knowledge_hook_files({}))
    assert set(files) == {LAUNCHER_REL, EXAMPLE_REL}
    example = json.loads(files[EXAMPLE_REL])
    command = example["hooks"]["Stop"][0]["hooks"][0]["command"]
    assert DIGEST_PLACEHOLDER not in command
    assert hashlib.sha256(files[LAUNCHER_REL].encode("utf-8")).hexdigest() in command
    assert "knowledge-refresh-stop.py" in command and command.startswith("python3 -I -S -c")
    assert list(example["hooks"]) == ["Stop"]  # it wires nothing else


def test_a_hook_written_in_another_language_is_left_alone(repo: Path, capsys) -> None:
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    body = "#!/usr/bin/env python3\nprint('project hook')\n"
    (hooks / "post-merge").write_text(body, encoding="utf-8")
    written = kh.install_event_hooks(hooks, "/opt/at")
    assert [p.name for p in written] == ["post-rewrite"]
    assert (hooks / "post-merge").read_text(encoding="utf-8") == body
    assert "not a shell script" in capsys.readouterr().err


def _home(script: Path) -> Path:
    """The directory a hook would run the launcher from: its project (nearest ``.git``), else its own folder."""
    for parent in script.parents:
        if (parent / ".git").exists():
            return parent
    return script.parent


def _project_with_launcher(tmp_path: Path, name: str = "proj") -> tuple[Path, Path]:
    """A project (marked by ``.git``) with the launcher installed where a Claude team has it."""
    project = tmp_path / name
    (project / ".git").mkdir(parents=True)
    script = project / ".claude" / "hooks" / "knowledge-refresh-stop.py"
    script.parent.mkdir(parents=True)
    script.write_text(dict(knowledge_hook_files({}))[LAUNCHER_REL], encoding="utf-8")
    return project, script


def test_launcher_runs_the_package_isolated_and_refuses_an_interpreter_in_the_project(tmp_path: Path) -> None:
    """A Stop hook runs outside the sandbox: nothing in the project may be importable or runnable by it."""
    launcher = dict(knowledge_hook_files({}))[LAUNCHER_REL]
    assert '"-I", "-m", "agentteams.knowledge_refresh"' in launcher and "cwd=root" not in launcher
    project, script = _project_with_launcher(tmp_path)
    (project / "bin").mkdir(parents=True)
    planted = project / "bin" / "python"
    marker = tmp_path / "ran"
    planted.write_text(f"#!/bin/sh\ntouch {marker}\necho '{{}}'\n", encoding="utf-8")
    planted.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("AGENTTEAMS_")}
    env.update(CLAUDE_PROJECT_DIR=str(project), AGENTTEAMS_PYTHON=str(planted))
    done = subprocess.run([sys.executable, str(script)], input="{}", capture_output=True, text=True, env=env,
                          cwd=_home(script))
    assert (done.returncode, done.stdout) == (0, "") and not marker.exists()
    assert "did not run" in done.stderr
    # An interpreter outside the project whose agentteams is the project itself is refused as well.
    outside = tmp_path / "outside-python"
    outside.write_text(f"#!/bin/sh\ncase \"$2\" in -c) echo {project}/agentteams/__init__.py ;; "
                       f"*) touch {marker}; echo '{{}}' ;; esac\n", encoding="utf-8")
    outside.chmod(0o755)
    env["AGENTTEAMS_PYTHON"] = str(outside)
    done = subprocess.run([sys.executable, str(script)], input="{}", capture_output=True, text=True, env=env,
                          cwd=_home(script))
    assert (done.returncode, done.stdout) == (0, "") and not marker.exists()
    assert "installed from inside this project" in done.stderr


def test_claude_team_gets_the_pair_and_no_settings_file() -> None:
    from agentteams.frameworks.claude import ClaudeAdapter

    rels = [rel for rel, _ in ClaudeAdapter().extra_output_files({"agent_slug_list": ["orchestrator"]})]
    assert LAUNCHER_REL in rels and EXAMPLE_REL in rels
    assert not any(rel.endswith("settings.json") for rel in rels)


def test_launcher_relays_a_decision_and_is_silent_on_any_failure(tmp_path: Path) -> None:
    project, script = _project_with_launcher(tmp_path)
    env = {k: v for k, v in os.environ.items() if not k.startswith("AGENTTEAMS_")}
    env.update(CLAUDE_PROJECT_DIR=str(project), AGENTTEAMS_PYTHON=str(tmp_path / "no-such-python"))
    done = subprocess.run([sys.executable, str(script)], input="{}", capture_output=True, text=True, env=env,
                          cwd=_home(script))
    assert (done.returncode, done.stdout) == (0, "")
    fake = tmp_path / "fake-python"
    # Answers the "where is agentteams" probe with a path outside the project, then the refresh itself.
    fake.write_text('#!/bin/sh\ncase "$2" in -c) echo /opt/site/agentteams/__init__.py ;; '
                    '*) echo \'{"decision": "block", "reason": "x"}\' ;; esac\n', encoding="utf-8")
    fake.chmod(0o755)
    env["AGENTTEAMS_PYTHON"] = str(fake)
    done = subprocess.run([sys.executable, str(script)], input="{}", capture_output=True, text=True, env=env,
                          cwd=_home(script))
    assert json.loads(done.stdout) == {"decision": "block", "reason": "x"}
    env["AGENTTEAMS_KNOWLEDGE_HOOK"] = "off"
    done = subprocess.run([sys.executable, str(script)], input="{}", capture_output=True, text=True, env=env,
                          cwd=_home(script))
    assert (done.returncode, done.stdout) == (0, "")


# --- root derivation, modes, spoofing -------------------------------------------------------

def _recording_python(tmp_path: Path) -> tuple[Path, Path]:
    """A fake interpreter: answers the package probe, records the refresh's arguments, reports."""
    args = tmp_path / "args"
    fake = tmp_path / "fake-python"
    fake.write_text('#!/bin/sh\ncase "$2" in -c) echo /opt/site/agentteams/__init__.py ;; '
                    f'*) echo "$@" > {args}; echo "agentteams: report line" >&2; '
                    'echo \'{"decision": "block", "reason": "x"}\' ;; esac\n', encoding="utf-8")
    fake.chmod(0o755)
    return fake, args


def _env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("AGENTTEAMS_") and k != "CLAUDE_PROJECT_DIR"}
    env.update(extra)
    return env


def _run(script: Path, *argv: str, payload: str = "{}", cwd: Path | None = None,
         **env: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *argv], input=payload, capture_output=True, text=True,
                          env=_env(**env), cwd=cwd or _home(script))


def test_root_is_found_from_the_launchers_location_and_a_working_directory_outside_it_is_refused(
        tmp_path: Path) -> None:
    project, script = _project_with_launcher(tmp_path)
    fake, args = _recording_python(tmp_path)
    sub = project / "src"
    sub.mkdir()
    done = _run(script, cwd=sub, AGENTTEAMS_PYTHON=str(fake))  # anywhere inside the project is fine
    assert json.loads(done.stdout) == {"decision": "block", "reason": "x"}
    assert args.read_text().split()[-3:] == ["--stop-hook", "--repo", os.path.realpath(project)]
    args.unlink()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    done = _run(script, cwd=elsewhere, AGENTTEAMS_PYTHON=str(fake))
    assert done.stdout == "" and "working directory is not inside the project" in done.stderr and not args.exists()


def test_a_git_planted_beside_the_launcher_stops_the_hook(tmp_path: Path) -> None:
    """A ``.git`` an agent plants beside the launcher would make git run in a directory whose config the
    agent wrote, and would shrink "the project". With two ``.git`` above the launcher nothing is run."""
    project, script = _project_with_launcher(tmp_path)
    (script.parent / ".git").mkdir()
    fake, args = _recording_python(tmp_path)
    done = _run(script, AGENTTEAMS_PYTHON=str(fake))
    assert done.stdout == "" and "project root is ambiguous" in done.stderr and not args.exists()


def test_an_interpreter_or_a_package_inside_the_project_is_refused(tmp_path: Path) -> None:
    project, script = _project_with_launcher(tmp_path)
    marker = tmp_path / "ran"
    planted = project / "venv-python"
    planted.write_text(f"#!/bin/sh\ntouch {marker}\necho /opt/site/agentteams/__init__.py\n", encoding="utf-8")
    planted.chmod(0o755)
    done = _run(script, AGENTTEAMS_PYTHON=str(planted))
    assert done.stdout == "" and not marker.exists() and "no absolute interpreter outside the project" in done.stderr
    outside = tmp_path / "outside-python"
    outside.write_text(f"#!/bin/sh\ncase \"$2\" in -c) echo {project}/agentteams/__init__.py ;; "
                       f"*) touch {marker} ;; esac\n", encoding="utf-8")
    outside.chmod(0o755)
    done = _run(script, AGENTTEAMS_PYTHON=str(outside))
    assert not marker.exists() and "installed from inside this project" in done.stderr


def test_a_symlinked_launcher_is_refused(tmp_path: Path) -> None:
    project, script = _project_with_launcher(tmp_path)
    elsewhere = tmp_path / "x"
    (elsewhere / ".git").mkdir(parents=True)
    real = elsewhere / "copy.py"
    real.write_text(script.read_text(encoding="utf-8"), encoding="utf-8")
    script.unlink()
    script.symlink_to(real)
    fake, args = _recording_python(tmp_path)
    done = _run(script, cwd=project, AGENTTEAMS_PYTHON=str(fake))
    assert done.stdout == "" and "did not run" in done.stderr and not args.exists()


@pytest.mark.skipif(shutil.which("bash") is None or shutil.which("python3") is None, reason="needs bash, python3")
@pytest.mark.parametrize("framework", ["claude", "codex"])
def test_claude_and_codex_commands_run_the_launcher_only_on_a_digest_match(tmp_path: Path, framework: str) -> None:
    project = tmp_path / "proj"
    (project / ".git").mkdir(parents=True)
    if framework == "claude":
        files = dict(knowledge_hook_files({}))
        base, launcher_rel = project / ".claude" / "agents", LAUNCHER_REL
        command = json.loads(files[EXAMPLE_REL])["hooks"]["Stop"][0]["hooks"][0]["command"]
    else:
        files = dict(session_hook_files("codex", {}))
        base, launcher_rel = project / ".codex" / "agents", SESSION_LAUNCHER_REL
        command = json.loads(files[f"{KIT_DIR_REL}/codex-hooks.example.json"])["hooks"]["Stop"][0]["hooks"][0]["command"]
    assert "python3 -I -S -c" in command
    for rel, text in files.items():
        target = (base / rel).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    fake, args = _recording_python(tmp_path)
    env = _env(AGENTTEAMS_PYTHON=str(fake), CLAUDE_PROJECT_DIR=str(project))
    done = subprocess.run(["bash", "-c", command], input="{}", capture_output=True, text=True, cwd=project, env=env)
    assert json.loads(done.stdout) == {"decision": "block", "reason": "x"}, done.stderr
    args.unlink()
    launcher = (base / launcher_rel).resolve()
    launcher.write_text(launcher.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
    done = subprocess.run(["bash", "-c", command], input="{}", capture_output=True, text=True, cwd=project, env=env)
    assert done.returncode != 0 and "--knowledge-hook-digest" in done.stderr and not args.exists()
    if framework == "codex":  # wired globally: in a project without the launcher the command exits quietly
        other = tmp_path / "other"
        other.mkdir()
        done = subprocess.run(["bash", "-c", command], input="{}", capture_output=True, text=True, cwd=other, env=env)
        assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_the_digest_command_prints_the_shipped_launchers_digest(capsys) -> None:
    from agentteams.cli.app import main as cli_main

    assert cli_main(["--knowledge-hook-digest"]) == 0
    printed = capsys.readouterr().out.strip()
    assert printed == hashlib.sha256(dict(knowledge_hook_files({}))[LAUNCHER_REL].encode("utf-8")).hexdigest()
    for framework in ("copilot-cli", "codex"):
        assert any(printed in text for _, text in session_hook_files(framework, {}))


def test_launcher_without_a_git_ancestor_refuses(tmp_path: Path) -> None:
    script = tmp_path / "loose" / "knowledge-refresh-stop.py"
    script.parent.mkdir()
    script.write_text(dict(knowledge_hook_files({}))[LAUNCHER_REL], encoding="utf-8")
    fake, args = _recording_python(tmp_path)
    done = _run(script, AGENTTEAMS_PYTHON=str(fake))
    if not done.stderr:  # pragma: no cover - a .git above the temporary directory
        pytest.skip("the temporary directory lies inside a git checkout")
    assert (done.returncode, done.stdout) == (0, "") and not args.exists()
    assert "no project root" in done.stderr


@pytest.mark.parametrize("claim", ["outside", "/", "relative/path", "inside\nx"])
def test_a_project_dir_claim_outside_the_root_is_refused(tmp_path: Path, claim: str) -> None:
    project, script = _project_with_launcher(tmp_path)
    (tmp_path / "outside").mkdir()
    fake, args = _recording_python(tmp_path)
    value = str(tmp_path / "outside") if claim == "outside" else (
        str(project) + "/" + claim if claim.startswith("inside") else claim)
    done = _run(script, AGENTTEAMS_PYTHON=str(fake), CLAUDE_PROJECT_DIR=value) if "\n" not in value else None
    if done is not None:  # an environment variable cannot carry a newline portably; the payload can
        assert (done.returncode, done.stdout) == (0, "") and not args.exists()
        assert "CLAUDE_PROJECT_DIR is not inside" in done.stderr
    done = _run(script, payload=json.dumps({"cwd": value}), AGENTTEAMS_PYTHON=str(fake))
    assert (done.returncode, done.stdout) == (0, "") and not args.exists()
    assert "payload's cwd is not inside" in done.stderr


def test_a_symlink_into_another_tree_is_not_inside_the_root(tmp_path: Path) -> None:
    project, script = _project_with_launcher(tmp_path)
    (tmp_path / "other").mkdir()
    (project / "link").symlink_to(tmp_path / "other")
    fake, args = _recording_python(tmp_path)
    done = _run(script, payload=json.dumps({"cwd": str(project / "link")}), AGENTTEAMS_PYTHON=str(fake))
    assert "payload's cwd is not inside" in done.stderr and not args.exists()
    done = _run(script, payload=json.dumps({"cwd": 7}), AGENTTEAMS_PYTHON=str(fake))
    assert "payload's cwd is not inside" in done.stderr and not args.exists()


def test_claims_inside_the_root_are_accepted(tmp_path: Path) -> None:
    project, script = _project_with_launcher(tmp_path)
    (project / "sub").mkdir()
    fake, args = _recording_python(tmp_path)
    done = _run(script, payload=json.dumps({"cwd": str(project / "sub")}), AGENTTEAMS_PYTHON=str(fake),
                CLAUDE_PROJECT_DIR=str(project))
    assert json.loads(done.stdout)["decision"] == "block" and args.exists()


@pytest.mark.parametrize(("mode", "flags"), [
    ("session-end", ["--event", "session-end", "--apply", "--repo"]),
    ("session-start", ["--event", "manual", "--repo"]),
])
def test_session_modes_report_on_stderr_and_never_block(tmp_path: Path, mode: str, flags: list[str]) -> None:
    project, script = _project_with_launcher(tmp_path)
    fake, args = _recording_python(tmp_path)
    done = _run(script, mode, AGENTTEAMS_PYTHON=str(fake))
    assert (done.returncode, done.stdout) == (0, "")
    assert "agentteams: report line" in done.stderr
    recorded = args.read_text().split()
    assert recorded[recorded.index("agentteams.knowledge_refresh") + 1:] == [*flags, os.path.realpath(project)]
    assert "--stop-hook" not in recorded


def test_stop_mode_is_the_default_and_explicit_stop_matches(tmp_path: Path) -> None:
    _project, script = _project_with_launcher(tmp_path)
    fake, args = _recording_python(tmp_path)
    assert _run(script, "stop", AGENTTEAMS_PYTHON=str(fake)).stdout == _run(script, AGENTTEAMS_PYTHON=str(fake)).stdout
    assert "--stop-hook" in args.read_text()


def test_unknown_mode_is_refused(tmp_path: Path) -> None:
    _project, script = _project_with_launcher(tmp_path)
    fake, args = _recording_python(tmp_path)
    done = _run(script, "rm-rf", AGENTTEAMS_PYTHON=str(fake))
    assert (done.returncode, done.stdout) == (0, "") and not args.exists()
    assert "unknown mode" in done.stderr and "rm-rf" not in done.stderr


# --- the Copilot and Codex kits -------------------------------------------------------------

_KIT_EVENTS = {"copilot-vscode": ["sessionStart", "sessionEnd"], "copilot-cli": ["sessionStart", "sessionEnd"],
               "codex": ["Stop"]}
_AGENTS_DIR = {"copilot-vscode": ".github/agents", "copilot-cli": ".github/agents", "codex": ".codex/agents"}


def _commands(framework: str, example: dict) -> list[str]:
    if framework == "codex":
        return [h["command"] for entry in example["hooks"]["Stop"] for h in entry["hooks"]]
    return [entry["bash"] for event in example["hooks"].values() for entry in event]


@pytest.mark.parametrize("framework", sorted(_KIT_EVENTS))
def test_kit_is_inert_and_carries_the_launchers_digest(framework: str) -> None:
    files = dict(session_hook_files(framework, {}))
    assert len(files) == 2 and all(rel.startswith(KIT_DIR_REL + "/") for rel in files)
    assert not any(".." in rel or rel.endswith("hooks.json") or "/hooks/" in rel for rel in files)
    launcher = files[SESSION_LAUNCHER_REL]
    assert launcher == dict(knowledge_hook_files({}))[LAUNCHER_REL]  # the same launcher text
    (example_rel,) = [rel for rel in files if rel != SESSION_LAUNCHER_REL]
    example = json.loads(files[example_rel])
    assert list(example["hooks"]) == _KIT_EVENTS[framework]
    digest = hashlib.sha256(launcher.encode("utf-8")).hexdigest()
    path = f"{_AGENTS_DIR[framework]}/{SESSION_LAUNCHER_REL}"
    for command in _commands(framework, example):
        assert command.startswith("python3 -I -S -c") and DIGEST_PLACEHOLDER not in command
        assert f" {path} {digest} " in command
    comment = " ".join(example["_comment"])
    assert "AGENTTEAMS_KNOWLEDGE_HOOK=off" in comment and ".github/agents" in comment and "UNVERIFIED" in comment
    if framework == "codex":
        assert "NEVER merge" in comment and "CODEX_HOME/hooks.json" in comment
        assert example["hooks"]["Stop"][0]["hooks"][0]["command"].endswith(" stop")
    else:
        assert example["version"] == 1 and ".github/hooks/agentteams-knowledge.json" in comment
        assert [e["bash"].rsplit(" ", 1)[1] for e in example["hooks"]["sessionStart"] + example["hooks"]["sessionEnd"]] \
            == ["session-start", "session-end"]
        assert all(e["cwd"] == "." and e["type"] == "command" for v in example["hooks"].values() for e in v)
        assert "powershell" not in json.dumps(example).lower()


@pytest.mark.skipif(shutil.which("bash") is None or shutil.which("python3") is None, reason="needs bash, python3")
def test_copilot_command_runs_the_launcher_only_on_a_digest_match(tmp_path: Path) -> None:
    files = dict(session_hook_files("copilot-vscode", {}))
    project = tmp_path / "proj"
    (project / ".git").mkdir(parents=True)
    for rel, text in files.items():
        (project / ".github" / "agents" / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / ".github" / "agents" / rel).write_text(text, encoding="utf-8")
    example = json.loads(files[f"{KIT_DIR_REL}/copilot-hooks.example.json"])
    command = example["hooks"]["sessionStart"][0]["bash"]
    fake, args = _recording_python(tmp_path)
    done = subprocess.run(["bash", "-c", command], input="{}", capture_output=True, text=True, cwd=project,
                          env=_env(AGENTTEAMS_PYTHON=str(fake)))
    assert (done.returncode, done.stdout) == (0, "")
    assert "--event manual" in args.read_text()
    args.unlink()
    launcher = project / ".github" / "agents" / SESSION_LAUNCHER_REL
    launcher.write_text(launcher.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
    done = subprocess.run(["bash", "-c", command], input="{}", capture_output=True, text=True, cwd=project,
                          env=_env(AGENTTEAMS_PYTHON=str(fake)))
    assert done.returncode != 0 and "does not match the digest" in done.stderr and not args.exists()


@pytest.mark.parametrize("framework", ["claude", "goose", "grok", "agents-md", "wasm", "anything"])
def test_other_frameworks_get_no_kit(framework: str) -> None:
    assert session_hook_files(framework, {}) == []


def test_adapters_emit_the_kit_only_for_copilot_and_codex() -> None:
    from agentteams.frameworks.agents_md import AgentsMdAdapter
    from agentteams.frameworks.claude import ClaudeAdapter
    from agentteams.frameworks.codex import CodexAdapter
    from agentteams.frameworks.copilot_cli import CopilotCLIAdapter
    from agentteams.frameworks.copilot_vscode import CopilotVSCodeAdapter
    from agentteams.frameworks.goose import GooseAdapter
    from agentteams.frameworks.grok import GrokAdapter

    manifest = {"agent_slug_list": ["orchestrator"]}
    for cls, expected in ((CopilotVSCodeAdapter, True), (CopilotCLIAdapter, True), (CodexAdapter, True),
                          (ClaudeAdapter, False), (GrokAdapter, False), (GooseAdapter, False),
                          (AgentsMdAdapter, False)):
        rels = [rel for rel, _ in cls().extra_output_files(manifest)]
        assert (SESSION_LAUNCHER_REL in rels) is expected, cls.__name__
        assert not any(rel.endswith(("hooks.json", "agentteams-knowledge.json")) for rel in rels)


# --- the neutral state location -------------------------------------------------------------

def test_stop_state_lives_under_the_xdg_state_directory(tmp_path: Path, monkeypatch) -> None:
    from agentteams.knowledge_report import _state_file

    monkeypatch.delenv("AGENTTEAMS_KNOWLEDGE_STATE_DIR", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    project = tmp_path / "proj"
    project.mkdir()
    digest = hashlib.sha256(os.path.realpath(project).encode("utf-8")).hexdigest()[:16]
    assert _state_file(project) == tmp_path / "xdg" / "agentteams" / "knowledge" / digest / "asked.json"
    monkeypatch.setenv("XDG_STATE_HOME", "relative")  # ignored, per the XDG spec
    assert _state_file(project) == Path.home() / ".local" / "state" / "agentteams" / "knowledge" / digest / "asked.json"
    before = _state_file(project)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-config"))  # no longer consulted
    assert _state_file(project) == before
    monkeypatch.setenv("AGENTTEAMS_KNOWLEDGE_STATE_DIR", str(tmp_path / "over"))
    assert _state_file(project).parent == tmp_path / "over" and _state_file(project).name.startswith("asked-")
